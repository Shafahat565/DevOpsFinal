"""The 8 FinOps rules. Each rule is a small function: context in, list of findings out."""
from dataclasses import dataclass, field
from statistics import mean

REQUIRED_TAGS = ("owner", "env", "project")
PENALTY = {"High": 10, "Medium": 5, "Low": 2}


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    stage: str       # Inform | Optimize | Operate
    severity: str    # High | Medium | Low
    why: str
    fix: str


RULES = {r.id: r for r in [
    Rule("FO-01", "Missing allocation tags", "Inform", "Medium",
         "Without owner, env and project tags nobody can be held responsible for the cost.", "Add the missing tags."),
    Rule("FO-02", "No budget alert", "Inform", "High",
         "A budget with no alert threshold gives no warning before money is overspent.", "Set an alert at 80 % of the budget."),
    Rule("FO-03", "Daily cost spike", "Inform", "High",
         "A day that costs far more than the recent average usually means a mistake or an attack.", "Find the resource behind the jump."),
    Rule("FO-04", "Idle VM", "Optimize", "High",
         "A VM with almost no CPU use still bills every hour.", "Stop or delete it after asking the owner."),
    Rule("FO-05", "Oversized VM", "Optimize", "Medium",
         "A large VM whose peak CPU stays low is paid for but never needed.", "Move to a smaller size."),
    Rule("FO-06", "Unattached disk", "Optimize", "Medium",
         "A disk attached to nothing is a leftover from a deleted VM.", "Snapshot if needed, then delete."),
    Rule("FO-07", "Old snapshot", "Optimize", "Low",
         "Snapshots older than 90 days are rarely restored but keep costing storage.", "Delete or move to archive."),
    Rule("FO-08", "Dev/test VM not scheduled off", "Operate", "Medium",
         "Non-production machines that run all night and weekend waste about two thirds of their cost.", "Add a stop/start schedule."),
]}


@dataclass
class Finding:
    rule: str
    resource: str
    detail: str
    monthly_saving: float = 0.0

    def record_id(self, project):
        return f"{project}/{self.rule}/{self.resource}"


@dataclass
class Context:
    resources: list
    budget: dict
    daily: list                     # [(date, total_cost)] sorted by date
    monthly_cost: dict = field(default_factory=dict)   # resourceId -> cost of last 30 days
    today: str = ""


def _vms(ctx): return [r for r in ctx.resources if r["type"] == "vm"]
def _money(x): return round(float(x), 2)


def check_tags(ctx):
    out = []
    for r in ctx.resources:
        missing = [t for t in REQUIRED_TAGS if not (r.get("tags") or {}).get(t)]
        if missing:
            out.append(Finding("FO-01", r["resourceId"], "missing tags: " + ", ".join(missing)))
    return out


def check_budget_alert(ctx):
    b = ctx.budget or {}
    if b.get("alertThreshold") in (None, 0):
        return [Finding("FO-02", "account-budget", f"budget ${b.get('monthlyBudget', 0):,.0f} has no alert threshold")]
    return []


def check_spike(ctx, window=7, factor=1.3, recent_days=30):
    out, vals = [], ctx.daily
    for i in range(window, len(vals)):
        date, total = vals[i]
        if ctx.today and date < _minus_days(ctx.today, recent_days):
            continue
        avg = mean(v for _, v in vals[i - window:i])
        if avg > 0 and total > factor * avg:
            out.append(Finding("FO-03", f"day-{date}", f"${total:.2f} vs 7-day average ${avg:.2f} (+{(total / avg - 1) * 100:.0f} %)"))
    return out


def _minus_days(date_str, n):
    from datetime import date, timedelta
    y, m, d = map(int, date_str.split("-"))
    return (date(y, m, d) - timedelta(days=n)).isoformat()


def check_idle(ctx):
    return [Finding("FO-04", r["resourceId"], f"average CPU {r['avgCpu7d']:.0f} % over 7 days",
                    _money(ctx.monthly_cost.get(r["resourceId"], 0))) for r in _vms(ctx) if r.get("avgCpu7d", 100) < 5]


def check_oversized(ctx):
    return [Finding("FO-05", r["resourceId"], f"size {r['size']} but peak CPU only {r['peakCpu7d']:.0f} %",
                    _money(ctx.monthly_cost.get(r["resourceId"], 0) * 0.5))
            for r in _vms(ctx) if r.get("size") in ("large", "xlarge") and r.get("peakCpu7d", 100) < 20 and r.get("avgCpu7d", 0) >= 5]


def check_unattached(ctx):
    return [Finding("FO-06", r["resourceId"], "disk is not attached to any VM",
                    _money(ctx.monthly_cost.get(r["resourceId"], 0))) for r in ctx.resources
            if r["type"] == "disk" and not r.get("attachedTo")]


def check_old_snapshots(ctx):
    return [Finding("FO-07", r["resourceId"], f"snapshot is {r['ageDays']} days old",
                    _money(ctx.monthly_cost.get(r["resourceId"], 0))) for r in ctx.resources
            if r["type"] == "snapshot" and r.get("ageDays", 0) > 90]


def check_schedule(ctx):
    return [Finding("FO-08", r["resourceId"], f"env={r['tags']['env']} runs 24/7 without a stop schedule",
                    _money(ctx.monthly_cost.get(r["resourceId"], 0) * 0.65))
            for r in _vms(ctx) if (r.get("tags") or {}).get("env") in ("dev", "test")
            and not r.get("scheduleOff") and r.get("avgCpu7d", 0) >= 5]


CHECKS = [check_tags, check_budget_alert, check_spike, check_idle, check_oversized, check_unattached,
          check_old_snapshots, check_schedule]


def evaluate(ctx):
    findings = []
    for fn in CHECKS:
        findings.extend(fn(ctx))
    return findings


def score(findings):
    return max(0, 100 - sum(PENALTY[RULES[f.rule].severity] for f in findings))
