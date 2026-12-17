import pytest
from cvf.finops import analytics, datagen, rules, scanner
from cvf.ledger import verify_chains

P = "demo-co"


def test_data_and_analytics(store):
    info = datagen.generate(store, P)
    assert info["resources"] == 25 and info["cost_items"] > 2000
    daily = analytics.daily_totals(store, P)
    assert len(daily) == 90 and daily[-1][0] == "2026-11-11"
    spike_day = "2026-11-09"
    avg = sum(v for d, v in daily if d != spike_day) / 89
    assert dict(daily)[spike_day] > 1.3 * avg
    assert set(analytics.monthly_by_service(store, P)["2026-11"]) == {"compute", "storage", "network"}
    by_proj = {r["project"]: r["cost"] for r in analytics.cost_by_project_tag(store, P, "2026-10-01")}
    assert "UNTAGGED" in by_proj and "platform" in by_proj
    bs = analytics.budget_status(store, P)
    assert bs["budget"] == 1400.0 and bs["spent"] > 0 and bs["alertThreshold"] is None
    assert bs["forecast"] > bs["spent"] and bs["variancePct"] > 0     # forecast for the whole month exceeds the budget


def test_first_scan_finds_all_planted_problems(store):
    datagen.generate(store, P)
    r = scanner.run_scan(store, P, "analyst")
    got = {(d["rule"], d["resource"]) for d in store.findings.find({"status": "OPEN"})}
    assert ("FO-02", "account-budget") in got and ("FO-03", "day-2026-11-09") in got
    assert {("FO-04", "vm-dev-02"), ("FO-04", "vm-tmp-9")} <= got
    assert ("FO-05", "vm-test-1") in got and ("FO-06", "disk-old-7") in got and ("FO-06", "disk-old-8") in got
    assert {("FO-07", "snap-db-2026-05"), ("FO-07", "snap-db-2026-06"), ("FO-07", "snap-web-2026-07")} <= got
    assert {("FO-08", "vm-dev-01"), ("FO-08", "vm-dev-03")} <= got
    assert {("FO-01", "vm-analytics-1"), ("FO-01", "vm-tmp-9")} <= got
    assert r["open"] == len(got) == 14
    assert r["score"] == 19 and r["scanNo"] == 1 and r["estimatedMonthlySaving"] > 200
    assert verify_chains(store)["issues"] == []


def test_rescan_without_changes_only_adds_scan_done(store):
    datagen.generate(store, P); scanner.run_scan(store, P, "a")
    n = store.events.count_documents({})
    r = scanner.run_scan(store, P, "a")
    assert store.events.count_documents({}) == n + 1 and r["scanNo"] == 2 and r["raised"] == 0 and r["fixed"] == 0


def test_fixes_produce_fixed_events_and_better_score(store):
    datagen.generate(store, P); scanner.run_scan(store, P, "a")
    datagen.apply_fixes(store, P, 1)
    r1 = scanner.run_scan(store, P, "a")
    assert r1["score"] == 69 and r1["fixed"] > 0
    datagen.apply_fixes(store, P, 2)
    r2 = scanner.run_scan(store, P, "a")
    assert r2["score"] == 90 and r2["open"] == 1
    fixed = store.events.find_one({"recordId": f"{P}/FO-04/vm-dev-02", "seq": 2})
    assert fixed["type"] == "FINDING_FIXED"
    assert verify_chains(store)["issues"] == []


def test_reopened_when_problem_returns(store):
    datagen.generate(store, P); scanner.run_scan(store, P, "a"); datagen.apply_fixes(store, P, 1); scanner.run_scan(store, P, "a")
    store.budgets.update_one({"project": P}, {"$set": {"alertThreshold": None}})
    r = scanner.run_scan(store, P, "a")
    assert r["reopened"] == 1
    assert [e["type"] for e in store.events.find({"recordId": f"{P}/FO-02/account-budget"}).sort("seq", 1)] == \
           ["FINDING_RAISED", "FINDING_FIXED", "FINDING_REOPENED"]


def test_scan_is_all_or_nothing(store, monkeypatch):
    datagen.generate(store, P)
    from cvf.finops import scanner as sc
    real, calls = sc.append_event, {"n": 0}
    def flaky(*a, **k):
        calls["n"] += 1
        if calls["n"] == 6: raise RuntimeError("disk full")
        return real(*a, **k)
    monkeypatch.setattr(sc, "append_event", flaky)
    with pytest.raises(RuntimeError):
        sc.run_scan(store, P, "a")
    assert store.events.count_documents({}) == 0 and store.findings.count_documents({}) == 0


def test_rule_unit_checks():
    ctx = rules.Context(resources=[{"resourceId": "v", "type": "vm", "size": "xlarge", "avgCpu7d": 6.0, "peakCpu7d": 10.0, "tags": {"env": "test"}}],
                        budget={"monthlyBudget": 100, "alertThreshold": 0.5}, daily=[], monthly_cost={"v": 100.0}, today="2026-11-11")
    ids = {f.rule for f in rules.evaluate(ctx)}
    assert ids == {"FO-01", "FO-05", "FO-08"}
    assert rules.score([]) == 100
