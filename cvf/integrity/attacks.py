"""Attack helpers used by the demo, the attack script and the tests. They act like someone with direct database access."""
from ..hashing import event_hash


def smart_edit(store, record_id, seq, mutate):
    """Change one event AND repair every hash and link after it, so the whole chain looks perfectly consistent.
    Layer 1 (the hash chain) cannot see this. Only the witness can."""
    prev = None
    for ev in list(store.events.find({"recordId": record_id, "seq": {"$gte": seq}}).sort("seq", 1)):
        if ev["seq"] == seq:
            mutate(ev)
        else:
            ev["prevHash"] = prev
        ev["entryHash"] = event_hash(ev)
        store.events.replace_one({"_id": ev["_id"]}, ev)
        prev = ev["entryHash"]
