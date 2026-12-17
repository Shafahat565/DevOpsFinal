"""Read-side analytics: MongoDB aggregation pipelines over cost_items."""
from .. import clock


def daily_totals(store, project):
    """Total cost per day.  Pipeline: $match -> $group -> $sort (uses index project+date)."""
    pipe = [{"$match": {"project": project}},
            {"$group": {"_id": "$date", "total": {"$sum": "$costUSD"}}},
            {"$sort": {"_id": 1}}]
    return [(r["_id"], round(r["total"], 2)) for r in store.cost_items.aggregate(pipe)]


def cost_by_resource(store, project, since):
    """Cost per resource since a date (used to price every finding)."""
    pipe = [{"$match": {"project": project, "date": {"$gte": since}}},
            {"$group": {"_id": "$resourceId", "cost": {"$sum": "$costUSD"}}}]
    return {r["_id"]: round(r["cost"], 2) for r in store.cost_items.aggregate(pipe)}


def monthly_by_service(store, project):
    """Cost per month and service (uses index month+service)."""
    pipe = [{"$match": {"project": project}},
            {"$group": {"_id": {"month": "$month", "service": "$service"}, "total": {"$sum": "$costUSD"}}}]
    out = {}
    for r in store.cost_items.aggregate(pipe):
        out.setdefault(r["_id"]["month"], {})[r["_id"]["service"]] = round(r["total"], 2)
    return dict(sorted(out.items()))


def cost_by_project_tag(store, project, since):
    """Showback: spend per 'project' tag.  Uses $lookup to join cost_items with resources."""
    pipe = [{"$match": {"project": project, "date": {"$gte": since}}},
            {"$group": {"_id": "$resourceId", "cost": {"$sum": "$costUSD"}}},
            {"$lookup": {"from": "resources", "localField": "_id", "foreignField": "resourceId", "as": "res"}},
            {"$unwind": "$res"},
            {"$group": {"_id": "$res.tags.project", "cost": {"$sum": "$cost"}, "resources": {"$sum": 1}}},
            {"$sort": {"cost": -1}}]
    rows = []
    for r in store.cost_items.aggregate(pipe):
        rows.append({"project": r["_id"] or "UNTAGGED", "cost": round(r["cost"], 2), "resources": r["resources"]})
    return sorted(rows, key=lambda x: -x["cost"])


def budget_status(store, project):
    """Month-to-date spend, a straight-line forecast for the whole month, and the variance against the budget."""
    import calendar
    today = clock.now()
    month = today.strftime("%Y-%m")
    spent = round(sum(r["total"] for r in store.cost_items.aggregate(
        [{"$match": {"project": project, "month": month}}, {"$group": {"_id": None, "total": {"$sum": "$costUSD"}}}])), 2)
    days_in_month = calendar.monthrange(today.year, today.month)[1]
    forecast = round(spent / today.day * days_in_month, 2) if today.day else spent
    b = store.budgets.find_one({"project": project}) or {}
    budget = b.get("monthlyBudget", 0)
    return {"month": month, "spent": spent, "forecast": forecast, "budget": budget, "alertThreshold": b.get("alertThreshold"),
            "variancePct": round((forecast - budget) / budget * 100, 1) if budget else 0.0}


def tag_coverage(store, project, since):
    """Share of spend that sits on resources carrying all required tags."""
    from .rules import REQUIRED_TAGS
    costs = cost_by_resource(store, project, since)
    total = sum(costs.values()) or 1
    tagged = 0.0
    for r in store.resources.find({"project": project}):
        if all((r.get("tags") or {}).get(t) for t in REQUIRED_TAGS):
            tagged += costs.get(r["resourceId"], 0)
    return round(tagged / total * 100, 1)
