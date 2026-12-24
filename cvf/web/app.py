"""Flask web app: five simple pages + a few actions. All state lives in MongoDB."""
import os, secrets
from functools import wraps

from flask import Flask, Response, abort, flash, jsonify, redirect, render_template, request, session, url_for

from .. import clock
from ..config import get_settings
from ..db import Store
from ..finops import analytics, datagen, live_rates, rules, scanner
from ..integrity import backup, recovery, sealer, verifier
from ..integrity.witness_client import WitnessClient
from ..ledger import history, verify_chains
from ..schema import check_password, hash_password
from . import charts

ROLE_CAN = {"load": {"analyst", "admin"}, "fix1": {"analyst", "admin"}, "fix2": {"analyst", "admin"}, "scan": {"analyst", "admin"},
            "seal": {"analyst", "admin"}, "verify": {"analyst", "reviewer", "admin"}, "backup": {"admin"}, "recover": {"admin"},
            "ack": {"analyst", "reviewer", "admin"}}
SERVICE_COLORS = {"compute": charts.NAVY, "storage": charts.TEAL, "network": charts.ORANGE}


def default_sources(settings):
    from pymongo import MongoClient
    out = []
    folder = recovery.latest_backup(settings.backup_dir)
    if folder and backup.check_backup(folder)[0]:
        out.append(recovery.BackupFileSource(folder))
    try:
        c = MongoClient(settings.delayed_uri, serverSelectionTimeoutMS=1500)
        c.admin.command("ping")
        out.append(recovery.DelayedReplicaSource(Store(c, settings.db_name, majority=False)))
    except Exception:
        pass
    return out


def create_app(store=None, witness=None, sources_factory=None, settings=None, rates_fetcher=None):
    settings = settings or get_settings()
    app = Flask(__name__)
    app.secret_key = settings.secret_key
    store = store or Store()
    witness = witness or WitnessClient(settings.witness_url, settings.witness_write_token, settings.witness_read_token)
    sources_factory = sources_factory or (lambda: default_sources(settings))
    project = settings.project
    state = {"verify": None}
    metrics_state = {"requests_total": 0}
    app.config["CV"] = {"store": store, "witness": witness, "state": state, "project": project}

    @app.before_request
    def _count_request():
        metrics_state["requests_total"] += 1

    # ---------------------------------------------------------------- auth helpers
    def user():
        return session.get("user")

    def login_required(f):
        @wraps(f)
        def w(*a, **k):
            if not user():
                return redirect(url_for("login"))
            return f(*a, **k)
        return w

    @app.context_processor
    def inject():
        n = store.alerts.count_documents({"severity": "critical", "ack": False}) if user() else 0
        return {"me": user(), "csrf": session.get("csrf", ""), "critical_alerts": n, "project": project,
                "can": lambda a: bool(user()) and user()["role"] in ROLE_CAN.get(a, ())}

    @app.template_filter("short")
    def short(h, n=8):
        return (h or "")[:n] + "…" if h and len(h) > n else (h or "")

    @app.template_filter("tm")
    def tm(ts):
        return (ts or "").replace("T", " ")[:19]

    # ---------------------------------------------------------------- login
    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            u = store.users.find_one({"username": request.form.get("username", "")})
            if u and check_password(request.form.get("password", ""), u["salt"], u["pwHash"]):
                session.clear()
                session["user"] = {"name": u["username"], "role": u["role"]}
                session["csrf"] = secrets.token_hex(16)
                return redirect(url_for("dashboard"))
            flash("Wrong username or password.", "error")
        return render_template("login.html")

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if user():
            return redirect(url_for("dashboard"))
        if request.method == "POST":
            uname = (request.form.get("username") or "").strip().lower()
            pw = request.form.get("password") or ""
            confirm = request.form.get("confirm") or ""
            role = request.form.get("role", "analyst")
            if role not in ("analyst", "reviewer"):
                role = "analyst"
            if len(uname) < 3 or not uname.replace("_", "").replace("-", "").isalnum():
                flash("Username must be at least 3 letters/numbers.", "error")
            elif len(pw) < 6:
                flash("Password must be at least 6 characters.", "error")
            elif pw != confirm:
                flash("Passwords do not match.", "error")
            elif store.users.find_one({"username": uname}):
                flash("That username is already taken.", "error")
            else:
                salt, h = hash_password(pw)
                store.users.insert_one({"username": uname, "role": role, "salt": salt, "pwHash": h})
                session.clear()
                session["user"] = {"name": uname, "role": role}
                session["csrf"] = secrets.token_hex(16)
                flash(f"Welcome {uname}! Your {role} account is ready.", "ok")
                return redirect(url_for("dashboard"))
        return render_template("register.html")

    @app.route("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    # ---------------------------------------------------------------- pages
    @app.route("/")
    @login_required
    def dashboard():
        last = store.events.find_one({"recordId": f"{project}/scan", "type": "SCAN_DONE"}, sort=[("seq", -1)])
        scans = list(store.events.find({"recordId": f"{project}/scan"}).sort("seq", -1).limit(8))[::-1]
        budget = analytics.budget_status(store, project)
        top = list(store.findings.find({"status": "OPEN"}).sort([("sevRank", -1), ("monthlySaving", -1)]).limit(6))
        v = state["verify"]
        return render_template("dashboard.html", last=last["payload"] | {"scanNo": last["seq"], "ts": last["ts"]} if last else None,
                               gauge=charts.gauge(last["payload"]["score"]) if last else None,
                               trend=charts.bars([s["payload"]["score"] for s in scans], [f"#{s['seq']}" for s in scans]),
                               budget=budget, coverage=analytics.tag_coverage(store, project, clock.days_ago(29)), top=top, verify=v,
                               rules=rules.RULES)

    @app.route("/findings")
    @login_required
    def findings():
        q = {}
        stage, status = request.args.get("stage", ""), request.args.get("status", "OPEN")
        if stage: q["stage"] = stage
        if status != "ALL": q["status"] = status
        rows = list(store.findings.find(q).sort([("status", -1), ("sevRank", -1), ("monthlySaving", -1)]))
        counts = {s: store.findings.count_documents({"stage": s, "status": "OPEN"}) for s in ("Inform", "Optimize", "Operate")}
        return render_template("findings.html", rows=rows, rules=rules.RULES, stage=stage, status=status, counts=counts,
                               total_open=sum(counts.values()))

    @app.route("/costs")
    @login_required
    def costs():
        monthly = analytics.monthly_by_service(store, project)
        months = list(monthly)[-4:]
        daily = analytics.daily_totals(store, project)[-30:]
        spikes = {f["resource"][4:] for f in store.findings.find({"rule": "FO-03", "status": "OPEN"})}
        waste = list(store.findings.find({"status": "OPEN", "monthlySaving": {"$gt": 0}}).sort("monthlySaving", -1))
        return render_template("costs.html", budget=analytics.budget_status(store, project),
                               stacked=charts.stacked(months, monthly, ["compute", "storage", "network"], SERVICE_COLORS,
                                                      (store.budgets.find_one({"project": project}) or {}).get("monthlyBudget")),
                               linec=charts.line(daily, spikes), alloc=analytics.cost_by_project_tag(store, project, clock.days_ago(29)),
                               waste=waste, saving=round(sum(w["monthlySaving"] for w in waste), 2), colors=SERVICE_COLORS)

    @app.route("/rates")
    @login_required
    def rates():
        region = request.args.get("region", "eastasia")
        currency = request.args.get("currency", "USD").upper()
        refresh = request.args.get("refresh", "") in ("1", "true", "yes")
        provider = request.args.get("provider", "ALL")
        category = request.args.get("category", "ALL")
        q = request.args.get("q", "")
        try:
            page = int(request.args.get("page", 1))
        except ValueError:
            page = 1
        try:
            per_page = int(request.args.get("per_page", 15))
        except ValueError:
            per_page = 15
        data = live_rates.get_live_cloud_rates(region=region, currency=currency,
                                               force_refresh=refresh, fetcher=rates_fetcher)
        paged = live_rates.query_offers(data["offers"], provider=provider, category=category,
                                        q=q, page=page, per_page=per_page)
        waste = list(store.findings.find({"status": "OPEN", "monthlySaving": {"$gt": 0}}))
        saving_usd = round(sum(w["monthlySaving"] for w in waste), 2)
        saving_local = round(saving_usd * data["fxRate"], 2)
        custom_offers = list(store.db["custom_offers"].find({"project": project}).sort("createdAt", -1))
        for co in custom_offers:
            co["monthlyLocal"] = round(float(co.get("monthlyUsd", 0)) * data["fxRate"], 2)
        bdoc = store.budgets.find_one({"project": project}) or {"monthlyBudget": 10000, "alertThreshold": 0.85}
        return render_template("rates.html", data=data, paged=paged,
                               regions=live_rates.REGIONS,
                               currencies=live_rates.CURRENCIES,
                               providers=live_rates.PROVIDERS,
                               categories=live_rates.CATEGORIES,
                               saving_usd=saving_usd, saving_local=saving_local,
                               custom_offers=custom_offers, budget_cfg=bdoc)

    @app.route("/offers/add", methods=["POST"])
    @login_required
    def offer_add():
        if user()["role"] not in ("analyst", "admin"):
            abort(403)
        if request.form.get("csrf") != session.get("csrf"):
            abort(400)
        sku = (request.form.get("sku") or "").strip()
        provider = (request.form.get("provider") or "Azure").strip()
        region = (request.form.get("region") or "eastasia").strip()
        offer_type = (request.form.get("offerType") or "Custom Offer").strip()
        note = (request.form.get("note") or "").strip()
        try:
            hourly = float(request.form.get("hourlyUsd") or 0)
        except ValueError:
            hourly = 0.0
        if not sku or hourly <= 0:
            flash("Please provide a valid SKU/offer name and hourly rate > 0.", "error")
            return redirect(request.referrer or url_for("rates"))
        offer_id = secrets.token_hex(6)
        monthly = round(hourly * live_rates.HOURS_PER_MONTH, 2)
        store.db["custom_offers"].insert_one({
            "offerId": offer_id,
            "project": project,
            "provider": provider,
            "sku": sku,
            "region": region,
            "offerType": offer_type,
            "hourlyUsd": round(hourly, 4),
            "monthlyUsd": monthly,
            "note": note,
            "addedBy": user()["name"],
            "createdAt": clock.now_iso(),
        })
        flash(f"Tracked offer '{sku}' (${monthly:,.2f}/mo) added to your FinOps catalog.", "ok")
        return redirect(request.referrer or url_for("rates"))

    @app.route("/offers/delete", methods=["POST"])
    @login_required
    def offer_delete():
        if user()["role"] not in ("analyst", "admin"):
            abort(403)
        if request.form.get("csrf") != session.get("csrf"):
            abort(400)
        oid = (request.form.get("offerId") or "").strip()
        res = store.db["custom_offers"].delete_one({"offerId": oid, "project": project})
        if res.deleted_count:
            flash("Offer removed from your FinOps catalog.", "ok")
        else:
            flash("Offer not found.", "error")
        return redirect(request.referrer or url_for("rates"))

    @app.route("/finops/auto-adjust", methods=["POST"])
    @login_required
    def finops_auto_adjust():
        if user()["role"] not in ("analyst", "admin"):
            abort(403)
        if request.form.get("csrf") != session.get("csrf"):
            abort(400)
        if request.form.get("final_confirm") != "yes":
            flash("Final verification checkbox must be ticked before applying FinOps auto-adjustments.", "error")
            return redirect(request.referrer or url_for("rates"))

        applied = []
        # Ensure base project data exists BEFORE applying custom budget or fixes
        if any(request.form.get(k) == "1" for k in ("chk_rightsize", "chk_policies", "chk_rescan")):
            if store.resources.count_documents({"project": project}) == 0:
                datagen.generate(store, project)

        # 1. Optional dynamic budget update (applied AFTER seeding so user's budget always wins)
        if request.form.get("chk_budget") == "1":
            try:
                new_budget = float(request.form.get("monthlyBudget") or 0)
            except ValueError:
                new_budget = 0.0
            if new_budget > 0:
                store.budgets.update_one(
                    {"project": project},
                    {"$set": {"monthlyBudget": round(new_budget, 2), "alertThreshold": 0.85}},
                    upsert=True,
                )
                applied.append(f"budget set to ${new_budget:,.0f}/mo")

        # 2. Optional quick-fix / right-sizing optimization
        if request.form.get("chk_rightsize") == "1":
            datagen.apply_fixes(store, project, 1)
            applied.append("Spot/right-sizing quick fixes applied")

        # 3. Optional full tagging & governance policy enforcement
        if request.form.get("chk_policies") == "1":
            datagen.apply_fixes(store, project, 2)
            applied.append("tagging & budget alert policies enforced")

        # 4. Optional immediate FinOps re-scan
        if request.form.get("chk_rescan") == "1":
            res = scanner.run_scan(store, project, user()["name"])
            applied.append(f"re-scanned (new score {res['score']}/100)")

        # 5. Optional immediate cryptographic witness seal
        if request.form.get("chk_seal") == "1":
            s_out = sealer.seal_due(store, witness, settings.seal_grace_seconds, force=True)
            applied.append(f"sealed {len(s_out)} batch(es)")

        if applied:
            flash("Verified FinOps Auto-Adjustment complete: " + " · ".join(applied) + ".", "ok")
        else:
            flash("No adjustment checkboxes were selected.", "error")
        return redirect(request.referrer or url_for("dashboard"))

    @app.route("/integrity")
    @login_required
    def integrity():
        batches = list(store.batches.find({}).sort("bucket", -1).limit(15))
        receipts = {r["bucket"] for r in store.receipts.find({}, {"bucket": 1})}
        v = state["verify"]
        bad = {}
        if v:
            for p in v["layer2"]["problems"]:
                bad.setdefault(p["bucket"], []).append(p["kind"])
        return render_template("integrity.html", batches=batches, receipts=receipts, verify=v, bad=bad,
                               n_events=store.events.estimated_document_count(), witness_up=witness.health(),
                               proof=state.get("proof"))

    @app.route("/alerts")
    @login_required
    def alerts():
        return render_template("alerts.html", rows=list(store.alerts.find({}).sort("ts", -1).limit(50)))

    @app.route("/history")
    @login_required
    def hist():
        rid = request.args.get("record", "")
        evs = history(store, rid) if rid else []
        chain = verify_chains(store, [rid]) if rid else {"issues": []}
        bad = {i["seq"] for i in chain["issues"]}
        return render_template("history.html", rid=rid, events=evs, bad=bad,
                               known=[d["recordId"] for d in store.findings.find({}, {"recordId": 1}).sort("recordId", 1)])

    @app.route("/prove")
    @login_required
    def prove():
        rid, seq = request.args.get("record", ""), int(request.args.get("seq", 1))
        state["proof"] = verifier.prove_event(store, witness, rid, seq) | {"record": rid, "seq": seq}
        return redirect(url_for("integrity") + "#proof")

    # ---------------------------------------------------------------- actions
    @app.route("/action/<name>", methods=["POST"])
    @login_required
    def action(name):
        if request.form.get("csrf") != session.get("csrf"):
            abort(400, "bad CSRF token")
        if user()["role"] not in ROLE_CAN.get(name, ()):
            abort(403)
        actor = user()["name"]
        try:
            if name == "load":
                info = datagen.generate(store, project); flash(f"Demo data loaded: {info['resources']} resources, {info['cost_items']} cost rows.", "ok")
            elif name in ("fix1", "fix2"):
                flash("Applied: " + "; ".join(datagen.apply_fixes(store, project, 1 if name == "fix1" else 2)), "ok")
            elif name == "scan":
                r = scanner.run_scan(store, project, actor)
                flash(f"Scan #{r['scanNo']} stored: score {r['score']}, {r['open']} open, {r['raised']} new, {r['fixed']} fixed.", "ok")
            elif name == "seal":
                res = sealer.seal_due(store, witness, settings.seal_grace_seconds, force=True)
                flash(f"Sealed {len(res)} minute(s); anchored: {sum(1 for r in res if r.get('anchored'))}.", "ok")
            elif name == "verify":
                state["verify"] = verifier.verify_all(store, witness); state["proof"] = None
                flash("Verification finished: " + ("ALL OK" if state["verify"]["ok"] else "PROBLEMS FOUND"), "ok" if state["verify"]["ok"] else "error")
                return redirect(url_for("integrity"))
            elif name == "backup":
                folder, m = backup.make_backup(store, settings.backup_dir); flash(f"Backup written to {folder}", "ok")
            elif name == "recover":
                out = recovery.recover(store, witness, sources_factory())
                state["verify"] = out["after"]; state["proof"] = None
                flash(f"Recovery: {out['restored']} restored, {out['failed']} failed. Verification after: " + ("OK" if out["after"]["ok"] else "STILL PROBLEMS"),
                      "ok" if out["after"]["ok"] else "error")
                return redirect(url_for("integrity"))
            elif name == "ack":
                store.alerts.update_many({"ack": False}, {"$set": {"ack": True}}); flash("Alerts acknowledged.", "ok")
        except Exception as e:      # show the real reason on screen instead of a blank 500 page
            flash(f"{name} failed: {e}", "error")
        return redirect(request.referrer or url_for("dashboard"))

    # ---------------------------------------------------------------- DevOps health & metrics
    @app.route("/health")
    def health():
        """Liveness & readiness probe endpoint for Docker and Kubernetes."""
        return jsonify({
            "status": "ok",
            "service": "chainvault-web",
            "project": project,
            "version": os.environ.get("APP_VERSION", "1.0.0"),
        }), 200

    @app.route("/metrics")
    def metrics():
        """Prometheus-compatible metrics endpoint scraped by Prometheus / Grafana."""
        try:
            open_findings = store.findings.count_documents({"status": "OPEN"})
            critical_alerts = store.alerts.count_documents({"severity": "critical", "ack": False})
            total_events = store.events.count_documents({})
            db_up = 1
        except Exception:
            open_findings = critical_alerts = total_events = 0
            db_up = 0

        lines = [
            "# HELP chainvault_up Whether the ChainVault web application is up.",
            "# TYPE chainvault_up gauge",
            "chainvault_up 1",
            "# HELP chainvault_db_up Whether MongoDB is reachable from the web application.",
            "# TYPE chainvault_db_up gauge",
            f"chainvault_db_up {db_up}",
            "# HELP chainvault_http_requests_total Total HTTP requests handled by the web app.",
            "# TYPE chainvault_http_requests_total counter",
            f"chainvault_http_requests_total {metrics_state['requests_total']}",
            "# HELP chainvault_open_findings_total Current count of OPEN FinOps findings.",
            "# TYPE chainvault_open_findings_total gauge",
            f"chainvault_open_findings_total {open_findings}",
            "# HELP chainvault_critical_alerts_total Current unacknowledged critical integrity alerts.",
            "# TYPE chainvault_critical_alerts_total gauge",
            f"chainvault_critical_alerts_total {critical_alerts}",
            "# HELP chainvault_events_total Total tamper-evident ledger events stored.",
            "# TYPE chainvault_events_total gauge",
            f"chainvault_events_total {total_events}",
            "# HELP chainvault_live_api_fetches_total Total successful live public Azure API fetches.",
            "# TYPE chainvault_live_api_fetches_total counter",
            f"chainvault_live_api_fetches_total {live_rates.live_fetch_count()}",
        ]
        return Response("\n".join(lines) + "\n", mimetype="text/plain; version=0.0.4; charset=utf-8")

    # ---------------------------------------------------------------- tiny JSON API
    @app.route("/api/summary")
    @login_required
    def api_summary():
        last = store.events.find_one({"recordId": f"{project}/scan"}, sort=[("seq", -1)])
        return jsonify({"project": project, "lastScan": last["payload"] | {"scanNo": last["seq"]} if last else None,
                        "budget": analytics.budget_status(store, project)})

    @app.route("/api/findings")
    @login_required
    def api_findings():
        return jsonify([{k: v for k, v in d.items() if k != "_id"} for d in store.findings.find({"status": "OPEN"}).sort("sevRank", -1)])

    @app.route("/api/verify")
    @login_required
    def api_verify():
        return jsonify(verifier.verify_all(store, witness))

    @app.route("/api/live-rates")
    @login_required
    def api_live_rates():
        region = request.args.get("region", "eastasia")
        currency = request.args.get("currency", "USD").upper()
        refresh = request.args.get("refresh", "") in ("1", "true", "yes")
        provider = request.args.get("provider", "ALL")
        category = request.args.get("category", "ALL")
        q = request.args.get("q", "")
        try:
            page = int(request.args.get("page", 1))
        except ValueError:
            page = 1
        try:
            per_page = int(request.args.get("per_page", 15))
        except ValueError:
            per_page = 15
        data = live_rates.get_live_cloud_rates(region=region, currency=currency,
                                               force_refresh=refresh, fetcher=rates_fetcher)
        paged = live_rates.query_offers(data["offers"], provider=provider, category=category,
                                        q=q, page=page, per_page=per_page)
        out = {k: v for k, v in data.items() if k != "_ts"}
        out["paged"] = paged
        return jsonify(out)

    return app


def main():
    import argparse
    ap = argparse.ArgumentParser(); ap.add_argument("--port", type=int, default=5000); ap.add_argument("--host", default="127.0.0.1")
    a = ap.parse_args()
    create_app().run(host=a.host, port=a.port, debug=False)


if __name__ == "__main__":
    main()
