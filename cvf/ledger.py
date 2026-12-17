"""The append-only, hash-chained event ledger (Layer 1 of the integrity design)."""
from pymongo.errors import DuplicateKeyError

from . import clock
from .hashing import GENESIS, event_hash

SEV_RANK = {"High": 3, "Medium": 2, "Low": 1}


def make_event(record_id, seq, etype, payload, actor, prev_hash, ts=None):
    ts = ts or clock.now_iso()
    ev = {"recordId": record_id, "seq": seq, "type": etype, "payload": payload, "actor": actor,
          "ts": ts, "bucket": clock.bucket_of(ts), "prevHash": prev_hash, "v": 1}
    ev["entryHash"] = event_hash(ev)
    return ev


def append_event(store, record_id, etype, payload, actor, session=None, ts=None, retries=3):
    """Add the next event to a record's chain. Never updates anything.

    The unique index (recordId, seq) makes two writers that read the same 'last event'
    collide: exactly one wins, the other gets DuplicateKeyError and retries.
    """
    attempt = 0
    while True:
        last = store.events.find_one({"recordId": record_id}, sort=[("seq", -1)], session=session)
        seq = 1 if last is None else last["seq"] + 1
        prev = GENESIS if last is None else last["entryHash"]
        ev = make_event(record_id, seq, etype, payload, actor, prev, ts)
        try:
            store.events.insert_one(ev, session=session)
            return ev
        except DuplicateKeyError:
            if session is not None or attempt >= retries:
                raise
            attempt += 1


def history(store, record_id):
    return list(store.events.find({"recordId": record_id}).sort("seq", 1))


def verify_chains(store, record_ids=None):
    """Layer 1: walk every chain in order and re-check sequence, links and hashes.
    Finds edits and broken links.  Cannot see deleted tails or deleted whole chains (Layer 2 does)."""
    query = {} if record_ids is None else {"recordId": {"$in": list(record_ids)}}
    issues, n_events, chains = [], 0, 0
    cur_rec, prev_hash, expect = None, GENESIS, 1
    for ev in store.events.find(query).sort([("recordId", 1), ("seq", 1)]):
        n_events += 1
        if ev["recordId"] != cur_rec:
            cur_rec, prev_hash, expect, chains = ev["recordId"], GENESIS, 1, chains + 1
        if ev["seq"] != expect:
            issues.append({"recordId": cur_rec, "seq": ev["seq"], "problem": "GAP", "detail": f"expected seq {expect}"})
        if ev["prevHash"] != prev_hash:
            issues.append({"recordId": cur_rec, "seq": ev["seq"], "problem": "BROKEN_LINK", "detail": "prevHash does not match previous entryHash"})
        if event_hash(ev) != ev["entryHash"]:
            issues.append({"recordId": cur_rec, "seq": ev["seq"], "problem": "BAD_HASH", "detail": "content does not match entryHash"})
        prev_hash, expect = ev["entryHash"], ev["seq"] + 1
    return {"chains": chains, "events": n_events, "issues": issues}


def rebuild_findings_current(store):
    """The findings_current collection is only a cache. This rebuilds it by replaying the ledger."""
    store.findings.delete_many({})
    state = {}
    for ev in store.events.find({"type": {"$ne": "SCAN_DONE"}}).sort([("recordId", 1), ("seq", 1)]):
        p = ev["payload"]
        if ev["type"] in ("FINDING_RAISED", "FINDING_REOPENED"):
            state[ev["recordId"]] = {"recordId": ev["recordId"], "project": p["project"], "rule": p["rule"], "stage": p["stage"],
                                     "severity": p["severity"], "sevRank": SEV_RANK[p["severity"]], "resource": p["resource"],
                                     "detail": p.get("detail", ""), "monthlySaving": p.get("monthlySaving", 0.0),
                                     "status": "OPEN", "firstSeen": state.get(ev["recordId"], {}).get("firstSeen", ev["ts"]),
                                     "lastChange": ev["ts"], "lastSeq": ev["seq"]}
        elif ev["type"] == "FINDING_FIXED" and ev["recordId"] in state:
            state[ev["recordId"]].update(status="FIXED", lastChange=ev["ts"], lastSeq=ev["seq"])
    for doc in state.values():
        store.findings.insert_one(doc)
    return len(state)
