"""Synthetic but realistic demo data: 90 days of cloud cost for a small company, with planted problems."""
import random

from .. import clock

# id, type, size, env, tags(None = full), cpu(avg,peak), attached, $/day, extras
_VMS = [
    ("web-prod-1", "large", "prod", "web", 55, 85, 4.0), ("web-prod-2", "large", "prod", "web", 48, 80, 4.0),
    ("api-prod-1", "xlarge", "prod", "api", 62, 90, 6.5), ("db-prod-1", "xlarge", "prod", "db", 70, 92, 7.5),
    ("worker-prod-1", "medium", "prod", "jobs", 40, 75, 2.2), ("vm-stage-1", "large", "stage", "web", 30, 70, 4.0),
    ("vm-dev-01", "medium", "dev", "web", 25, 60, 2.0), ("vm-dev-02", "medium", "dev", "web", 2, 6, 2.0),
    ("vm-dev-03", "small", "dev", "api", 18, 45, 1.0), ("vm-test-1", "xlarge", "test", "api", 7, 14, 6.0),
]


def _res(rid, rtype, project, tags, **kw):
    d = {"resourceId": rid, "project": project, "type": rtype, "tags": tags}
    d.update(kw)
    return d


def build_inventory(project):
    """Returns (resources, daily_cost_per_resource: {id: (service, $/day)})."""
    res, rate = [], {}
    for rid, size, env, team, avg, peak, daily in _VMS:
        res.append(_res(rid, "vm", project, {"owner": f"{team}-team", "env": env, "project": team}, size=size,
                        avgCpu7d=float(avg), peakCpu7d=float(peak), scheduleOff=(rid == "vm-test-1")))
        rate[rid] = ("compute", daily)
    # planted tag problems
    res.append(_res("vm-analytics-1", "vm", project, {"owner": "bi-team", "env": "prod"}, size="large", avgCpu7d=35.0, peakCpu7d=70.0, scheduleOff=False))
    rate["vm-analytics-1"] = ("compute", 4.0)
    res.append(_res("vm-tmp-9", "vm", project, {}, size="small", avgCpu7d=3.0, peakCpu7d=5.0, scheduleOff=False))
    rate["vm-tmp-9"] = ("compute", 1.0)
    for rid, vm, daily in [("disk-web-1", "web-prod-1", 0.8), ("disk-web-2", "web-prod-2", 0.8), ("disk-api-1", "api-prod-1", 1.0),
                           ("disk-db-1", "db-prod-1", 1.5), ("disk-test-1", "vm-test-1", 0.4)]:
        res.append(_res(rid, "disk", project, {"owner": "platform-team", "env": "prod", "project": "platform"}, attachedTo=vm))
        rate[rid] = ("storage", daily)
    for rid, daily in [("disk-old-7", 0.7), ("disk-old-8", 0.5)]:     # planted: unattached
        res.append(_res(rid, "disk", project, {"owner": "platform-team", "env": "prod", "project": "platform"}, attachedTo=None))
        rate[rid] = ("storage", daily)
    for rid, age, daily in [("snap-db-2026-05", 160, 0.2), ("snap-db-2026-06", 130, 0.2), ("snap-web-2026-07", 100, 0.15), ("snap-db-2026-11", 5, 0.1)]:
        res.append(_res(rid, "snapshot", project, {"owner": "platform-team", "env": "prod", "project": "platform"}, ageDays=age))
        rate[rid] = ("storage", daily)
    res.append(_res("bucket-logs", "bucket", project, {"owner": "platform-team", "env": "prod", "project": "platform"}))
    rate["bucket-logs"] = ("storage", 1.2)
    res.append(_res("lb-prod", "lb", project, {"owner": "platform-team", "env": "prod", "project": "platform"}))
    rate["lb-prod"] = ("network", 0.8)
    return res, rate


def generate(store, project, days=90, seed=42, budget=1400.0):
    """Replace this project's demo data. Returns counts."""
    for col in (store.resources, store.cost_items, store.budgets):
        col.delete_many({"project": project})
    rnd = random.Random(seed)
    resources, rate = build_inventory(project)
    store.resources.insert_many(resources)
    rows = []
    spike_day = clock.days_ago(2)
    for i in range(days - 1, -1, -1):
        date = clock.days_ago(i)
        for rid, (service, daily) in rate.items():
            rows.append({"date": date, "month": date[:7], "resourceId": rid, "service": service, "project": project,
                         "costUSD": round(daily * (1 + rnd.uniform(-0.04, 0.04)), 4)})
        if date == spike_day:   # planted anomaly: a burst of data transfer on the load balancer
            rows.append({"date": date, "month": date[:7], "resourceId": "lb-prod", "service": "network", "project": project, "costUSD": 25.0})
    for k in range(0, len(rows), 1000):
        store.cost_items.insert_many(rows[k:k + 1000])
    store.budgets.insert_one({"project": project, "monthlyBudget": float(budget), "alertThreshold": None})
    return {"resources": len(resources), "cost_items": len(rows), "budget": budget}


def apply_fixes(store, project, level=1):
    """Simulate engineers fixing problems. level 1 = quick wins, level 2 = everything except the spike."""
    done = []
    if level >= 1:
        store.resources.update_one({"resourceId": "vm-analytics-1"}, {"$set": {"tags.project": "analytics"}}); done.append("tagged vm-analytics-1")
        store.budgets.update_one({"project": project}, {"$set": {"alertThreshold": 0.8}}); done.append("set budget alert at 80 %")
        for rid in ("vm-dev-02", "vm-tmp-9", "disk-old-7", "disk-old-8"):
            store.resources.delete_one({"resourceId": rid}); done.append(f"terminated {rid}")
    if level >= 2:
        store.resources.update_one({"resourceId": "vm-test-1"}, {"$set": {"size": "large", "peakCpu7d": 45.0, "avgCpu7d": 25.0}}); done.append("resized vm-test-1")
        for rid in ("snap-db-2026-05", "snap-db-2026-06", "snap-web-2026-07"):
            store.resources.delete_one({"resourceId": rid}); done.append(f"deleted {rid}")
        store.resources.update_many({"tags.env": "dev", "type": "vm"}, {"$set": {"scheduleOff": True}}); done.append("scheduled dev VMs off at night")
    return done
