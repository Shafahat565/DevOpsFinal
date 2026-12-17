"""Change-stream watcher: any UPDATE / REPLACE / DELETE / DROP on the ledger collections raises an alert at once.
Change streams need a replica set.  The decision logic is in handle_change() so it can be unit-tested."""
from .. import clock

WATCHED = ("events", "batches", "receipts")
BAD_OPS = {"update": "EVENT_UPDATED", "replace": "EVENT_REPLACED", "delete": "EVENT_DELETED", "drop": "COLLECTION_DROPPED",
           "rename": "COLLECTION_RENAMED", "dropDatabase": "DATABASE_DROPPED"}


def is_maintenance(store):
    m = store.maintenance.find_one({"_id": "recovery"})
    return bool(m and m.get("active"))


def set_maintenance(store, active, note=""):
    store.maintenance.update_one({"_id": "recovery"}, {"$set": {"active": active, "note": note, "ts": clock.now_iso()}}, upsert=True)


def handle_change(store, change):
    """Turn one change-stream event into an alert document (or None for harmless inserts)."""
    op = change.get("operationType")
    coll = (change.get("ns") or {}).get("coll", "")
    if op not in BAD_OPS or (coll and coll not in WATCHED and op not in ("dropDatabase",)):
        return None
    detail = {"collection": coll, "op": op, "documentKey": str((change.get("documentKey") or {}).get("_id", ""))}
    ud = change.get("updateDescription") or {}
    if ud.get("updatedFields"):
        detail["fields"] = sorted(ud["updatedFields"].keys())
    fd = change.get("fullDocument") or {}
    if fd.get("recordId"):
        detail["recordId"], detail["seq"] = fd["recordId"], fd.get("seq")
    expected = is_maintenance(store)
    alert = {"ts": clock.now_iso(), "severity": "info" if expected else "critical", "kind": BAD_OPS[op],
             "detail": detail, "expected": expected, "ack": False}
    store.alerts.insert_one(alert)
    return alert


def run_monitor(store, on_alert=print):
    """Blocking loop for scripts/run_monitor.py."""
    pipeline = [{"$match": {"operationType": {"$in": list(BAD_OPS)}}}]
    with store.db.watch(pipeline, full_document="updateLookup") as stream:
        for change in stream:
            a = handle_change(store, change)
            if a and on_alert:
                on_alert(f"[{a['severity'].upper()}] {a['kind']} {a['detail']}")
