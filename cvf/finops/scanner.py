"""Run the rules and write the results to the ledger inside ONE transaction."""
from .. import clock
from ..ledger import SEV_RANK, append_event
from . import analytics, rules


def load_context(store, project):
    today = clock.today_str()
    resources = list(store.resources.find({"project": project}, {"_id": 0}))
    return rules.Context(resources=resources, budget=store.budgets.find_one({"project": project}) or {},
                         daily=analytics.daily_totals(store, project),
                         monthly_cost=analytics.cost_by_resource(store, project, clock.days_ago(29)), today=today)


def run_scan(store, project, actor):
    """Compare today's rule failures with the stored state and append only the CHANGES.

    A finding that is new -> FINDING_RAISED; one that came back -> FINDING_REOPENED;
    one that no longer fails -> FINDING_FIXED; always one SCAN_DONE with the score.
    Everything happens in one transaction: either the whole scan is stored or none of it.
    """
    ctx = load_context(store, project)
    failing = {f.record_id(project): f for f in rules.evaluate(ctx)}
    score = rules.score(failing.values())

    def work(session):
        known = {d["recordId"]: d for d in store.findings.find({"project": project}, session=session)}
        counts = {"raised": 0, "reopened": 0, "fixed": 0}
        for rid, f in failing.items():
            rule = rules.RULES[f.rule]
            cur = known.get(rid)
            if cur and cur["status"] == "OPEN":
                continue
            payload = {"project": project, "rule": f.rule, "stage": rule.stage, "severity": rule.severity, "resource": f.resource,
                       "detail": f.detail, "monthlySaving": f.monthly_saving}
            etype = "FINDING_REOPENED" if cur else "FINDING_RAISED"
            ev = append_event(store, rid, etype, payload, actor, session=session)
            counts["reopened" if cur else "raised"] += 1
            doc = dict(payload, recordId=rid, status="OPEN", sevRank=SEV_RANK[rule.severity], lastChange=ev["ts"], lastSeq=ev["seq"],
                       firstSeen=cur["firstSeen"] if cur else ev["ts"])
            store.findings.replace_one({"recordId": rid}, doc, upsert=True, session=session)
        for rid, cur in known.items():
            if cur["status"] == "OPEN" and rid not in failing:
                payload = {"project": project, "rule": cur["rule"], "stage": cur["stage"], "severity": cur["severity"], "resource": cur["resource"],
                           "detail": "no longer failing", "monthlySaving": cur.get("monthlySaving", 0.0)}
                ev = append_event(store, rid, "FINDING_FIXED", payload, actor, session=session)
                store.findings.update_one({"recordId": rid}, {"$set": {"status": "FIXED", "lastChange": ev["ts"], "lastSeq": ev["seq"]}}, session=session)
                counts["fixed"] += 1
        by_sev = {s: sum(1 for f in failing.values() if rules.RULES[f.rule].severity == s) for s in ("High", "Medium", "Low")}
        by_stage = {s: sum(1 for f in failing.values() if rules.RULES[f.rule].stage == s) for s in ("Inform", "Optimize", "Operate")}
        saving = round(sum(f.monthly_saving for f in failing.values()), 2)
        summary = {"project": project, "score": score, "open": len(failing), "bySeverity": by_sev, "byStage": by_stage,
                   "estimatedMonthlySaving": saving, **counts}
        done = append_event(store, f"{project}/scan", "SCAN_DONE", summary, actor, session=session)
        return dict(summary, scanNo=done["seq"], ts=done["ts"])

    return store.transaction(work)
