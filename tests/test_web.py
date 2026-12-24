import re
from cvf.web.app import create_app
from cvf.finops import datagen
from cvf.integrity import sealer

P = "demo-co"


def make_client(store, witness, role="analyst"):
    app = create_app(store=store, witness=witness, sources_factory=lambda: [])
    c = app.test_client()
    r = c.post("/login", data={"username": role, "password": role + "123"}, follow_redirects=False)
    assert r.status_code == 302
    with c.session_transaction() as s: token = s["csrf"]
    return c, token


def act(c, token, name, **kw):
    return c.post(f"/action/{name}", data={"csrf": token, **kw}, follow_redirects=True)


def test_login_required_and_wrong_password(store, witness):
    app = create_app(store=store, witness=witness, sources_factory=lambda: [])
    c = app.test_client()
    assert c.get("/").status_code == 302 and "/login" in c.get("/").headers["Location"]
    r = c.post("/login", data={"username": "analyst", "password": "bad"})
    assert b"Wrong username or password" in r.data


def test_full_story_through_the_web(store, witness, fclock):
    c, t = make_client(store, witness, "admin")
    assert b"No scan yet" in c.get("/").data
    assert b"Demo data loaded" in act(c, t, "load").data
    r = act(c, t, "scan"); assert b"score 19" in r.data
    for page in ("/", "/findings", "/findings?stage=Optimize", "/costs", "/integrity", "/alerts", f"/history?record={P}/FO-04/vm-dev-02"):
        assert c.get(page).status_code == 200, page
    assert b"vm-dev-02" in c.get("/findings").data and b"UNTAGGED" in c.get("/costs").data
    fclock.advance(minutes=2)
    assert b"Sealed 1 minute" in act(c, t, "seal").data
    assert b"ALL OK" in act(c, t, "verify").data
    # attack, then the page must show it
    store.events.update_one({"recordId": f"{P}/FO-04/vm-dev-02", "seq": 1}, {"$set": {"payload.monthlySaving": 1.0}})
    page = act(c, t, "verify").data
    assert b"PROBLEMS FOUND" in page and b"MODIFIED" in page and b"TAMPER DETECTED" in page
    assert b"INTEGRITY" not in page and b"TAMPERING OR DAMAGE" in c.get("/").data
    r = c.get(f"/prove?record={P}/FO-02/account-budget&seq=1", follow_redirects=True)
    assert r.status_code == 200
    assert c.get("/api/summary").get_json()["lastScan"]["score"] == 19
    assert len(c.get("/api/findings").get_json()) == 14


def test_roles_and_csrf(store, witness):
    c, t = make_client(store, witness, "reviewer")
    assert c.post("/action/load", data={"csrf": t}).status_code == 403          # reviewer cannot load data
    assert c.post("/action/recover", data={"csrf": t}).status_code == 403
    assert c.post("/action/verify", data={"csrf": "wrong"}).status_code == 400   # bad CSRF token
    assert c.post("/action/verify", data={"csrf": t}).status_code == 302          # reviewer may verify
    c2, t2 = make_client(store, witness, "analyst")
    assert c2.post("/action/backup", data={"csrf": t2}).status_code == 403        # only admin


def test_recovery_button(store, witness, fclock, tmp_path):
    from cvf.integrity import backup, recovery
    c, t = make_client(store, witness, "admin")
    act(c, t, "load"); act(c, t, "scan"); fclock.advance(minutes=2); act(c, t, "seal")
    folder, _ = backup.make_backup(store, str(tmp_path))
    store.events.delete_many({})
    c.application.config["CV"]  # app created with sources_factory returning []; build a fresh app with a real source
    app = create_app(store=store, witness=witness, sources_factory=lambda: [recovery.BackupFileSource(folder)])
    c2 = app.test_client(); c2.post("/login", data={"username": "admin", "password": "admin123"})
    with c2.session_transaction() as s: t2 = s["csrf"]
    out = c2.post("/action/recover", data={"csrf": t2}, follow_redirects=True).data
    assert b"Recovery:" in out and b"Verification after: OK" in out


def test_health_and_prometheus_metrics(store, witness):
    app = create_app(store=store, witness=witness, sources_factory=lambda: [])
    c = app.test_client()
    r_health = c.get("/health")
    assert r_health.status_code == 200
    body = r_health.get_json()
    assert body["status"] == "ok" and body["service"] == "chainvault-web"

    r_metrics = c.get("/metrics")
    assert r_metrics.status_code == 200
    assert "text/plain" in r_metrics.content_type
    text = r_metrics.data.decode("utf-8")
    assert "chainvault_up 1" in text
    assert "chainvault_http_requests_total" in text
    assert "chainvault_open_findings_total" in text
    assert "chainvault_live_api_fetches_total" in text


def test_live_cloud_rates_dashboard_and_fallback(store, witness):
    from cvf.finops import live_rates
    live_rates.clear_cache()

    def mock_fetcher(url):
        if "open.er-api.com" in url:
            return {"rates": {"PKR": 280.0, "EUR": 0.92}}
        return {
            "Items": [
                {"armSkuName": "Standard_B1s", "meterName": "B1s", "productName": "Virtual Machines BS Series",
                 "type": "Consumption", "unitOfMeasure": "1 Hour", "retailPrice": 0.01},
                {"armSkuName": "Standard_B2s", "meterName": "B2s Spot", "productName": "Virtual Machines BS Series",
                 "type": "Consumption", "unitOfMeasure": "1 Hour", "retailPrice": 0.004},
            ]
        }

    app = create_app(store=store, witness=witness, sources_factory=lambda: [], rates_fetcher=mock_fetcher)
    c = app.test_client()
    c.post("/login", data={"username": "analyst", "password": "analyst123"})

    r_page = c.get("/rates?region=eastasia&currency=PKR&refresh=1")
    assert r_page.status_code == 200
    assert b"LIVE API" in r_page.data
    assert b"Standard_B1s" in r_page.data
    assert b"Spot Deal" in r_page.data

    r_api = c.get("/api/live-rates?region=eastasia&currency=PKR")
    assert r_api.status_code == 200
    payload = r_api.get_json()
    assert payload["isLive"] is True and payload["currency"] == "PKR" and payload["fxRate"] == 280.0
    assert payload["azureLiveCount"] == 2 and payload["offersCount"] >= 40 and payload["spotDiscountPct"] == 60

    # Verify graceful fallback when external API is unreachable
    def broken_fetcher(_url):
        raise OSError("network offline")

    app_off = create_app(store=store, witness=witness, sources_factory=lambda: [], rates_fetcher=broken_fetcher)
    c2 = app_off.test_client()
    c2.post("/login", data={"username": "analyst", "password": "analyst123"})
    r_fb = c2.get("/api/live-rates?region=eastus&currency=USD&refresh=1")
    assert r_fb.status_code == 200
    fb = r_fb.get_json()
    assert fb["isLive"] is False and fb["sourceStatus"] == "FALLBACK SNAPSHOT" and fb["offersCount"] >= 4


def test_user_registration_and_login(store, witness):
    app = create_app(store=store, witness=witness, sources_factory=lambda: [])
    c = app.test_client()
    # Register a brand-new analyst account
    r = c.post("/register", data={"username": "shafaqat", "password": "secret123", "confirm": "secret123", "role": "analyst"}, follow_redirects=True)
    assert r.status_code == 200 and b"Welcome shafaqat" in r.data
    # Log out and log back in with the new credentials
    c.get("/logout")
    r_login = c.post("/login", data={"username": "shafaqat", "password": "secret123"}, follow_redirects=False)
    assert r_login.status_code == 302
    # Duplicate username is cleanly rejected
    c.get("/logout")
    r_dup = c.post("/register", data={"username": "shafaqat", "password": "secret123", "confirm": "secret123", "role": "reviewer"})
    assert b"already taken" in r_dup.data


def test_custom_offers_crud_and_verified_auto_adjust(store, witness):
    c, t = make_client(store, witness, "analyst")

    # 1. Add custom offer
    r_add = c.post("/offers/add", data={
        "csrf": t, "provider": "Azure", "sku": "Standard_B2s_Spot",
        "region": "eastasia", "offerType": "Spot Deal", "hourlyUsd": "0.015",
        "note": "Dev cluster savings",
    }, follow_redirects=True)
    assert r_add.status_code == 200 and b"Standard_B2s_Spot" in r_add.data
    saved = store.db["custom_offers"].find_one({"sku": "Standard_B2s_Spot"})
    assert saved is not None and saved["monthlyUsd"] == 10.95

    # 2. Delete custom offer
    r_del = c.post("/offers/delete", data={"csrf": t, "offerId": saved["offerId"]}, follow_redirects=True)
    assert r_del.status_code == 200 and b"Offer removed" in r_del.data
    assert store.db["custom_offers"].find_one({"offerId": saved["offerId"]}) is None

    # 3. Reviewer cannot add or auto-adjust (RBAC 403)
    cr, tr = make_client(store, witness, "reviewer")
    assert cr.post("/offers/add", data={"csrf": tr, "sku": "X", "hourlyUsd": "0.1"}).status_code == 403
    assert cr.post("/finops/auto-adjust", data={"csrf": tr, "final_confirm": "yes"}).status_code == 403

    # 4. Auto-adjust without Final Verification checkbox is blocked
    r_no = c.post("/finops/auto-adjust", data={"csrf": t, "chk_budget": "1", "monthlyBudget": "8500"}, follow_redirects=True)
    assert b"Final verification checkbox must be ticked" in r_no.data

    # 5. Auto-adjust WITH Final Verification checkbox updates budget, applies fixes, and rescans
    r_ok = c.post("/finops/auto-adjust", data={
        "csrf": t, "chk_budget": "1", "monthlyBudget": "8500",
        "chk_rightsize": "1", "chk_rescan": "1", "final_confirm": "yes",
    }, follow_redirects=True)
    assert r_ok.status_code == 200 and b"Verified FinOps Auto-Adjustment complete" in r_ok.data
    assert store.budgets.find_one({"project": P})["monthlyBudget"] == 8500.0


def test_live_rates_multi_cloud_search_and_pagination(store, witness):
    def broken_fetcher(_url):
        raise OSError("offline")

    app = create_app(store=store, witness=witness, sources_factory=lambda: [], rates_fetcher=broken_fetcher)
    c = app.test_client()
    c.post("/login", data={"username": "analyst", "password": "analyst123"})

    # 1. Direct search for "EC2" finds AWS EC2 instances
    r_ec2 = c.get("/rates?q=EC2&region=eastus&currency=USD")
    assert r_ec2.status_code == 200
    assert b"t3.micro" in r_ec2.data and b"AWS" in r_ec2.data

    # 2. Provider filter (GCP) returns only GCP offers
    r_gcp = c.get("/api/live-rates?provider=GCP&per_page=50")
    assert r_gcp.status_code == 200
    gcp_paged = r_gcp.get_json()["paged"]
    assert gcp_paged["total"] >= 5
    assert all(item["provider"] == "GCP" for item in gcp_paged["items"])

    # 3. Category filter (Database) returns multi-cloud databases
    r_db = c.get("/api/live-rates?category=Database&per_page=50")
    db_paged = r_db.get_json()["paged"]
    assert db_paged["total"] >= 4
    assert all(item["category"] == "Database" for item in db_paged["items"])

    # 4. Pagination returns distinct slices across page 1 and page 2
    p1 = c.get("/api/live-rates?per_page=10&page=1").get_json()["paged"]
    p2 = c.get("/api/live-rates?per_page=10&page=2").get_json()["paged"]
    assert p1["totalPages"] >= 4 and len(p1["items"]) == 10 and len(p2["items"]) == 10
    assert p1["items"][0]["sku"] != p2["items"][0]["sku"]

