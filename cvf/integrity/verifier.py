"""Check the database against the witness and say exactly what is MODIFIED, MISSING or EXTRA."""
from .. import clock
from ..hashing import event_hash, merkle_root, merkle_proof, verify_proof
from ..ledger import verify_chains
from .sealer import batch_hash
from .witness_client import WitnessUnavailable


def verify_batches(store, witness, last_n=None, bucket=None):
    problems, ok_batches, checked = [], 0, 0
    query = {"bucket": bucket} if bucket else {}
    batches = list(store.batches.find(query).sort("bucket", 1))
    if last_n and not bucket:
        batches = batches[-last_n:]
    witness_ok = True
    anchors = {}
    if witness is not None:
        try:
            anchors = {a["bucket"]: a for a in witness.list()}
        except WitnessUnavailable:
            witness_ok = False
    prev = None
    db_buckets = {b["bucket"] for b in store.batches.find({}, {"bucket": 1})}
    if witness_ok and witness is not None and not bucket:
        for bk in sorted(anchors):
            if bk not in db_buckets and (not batches or bk >= batches[0]["bucket"] or last_n is None):
                problems.append({"bucket": bk, "kind": "BATCH_MISSING", "detail": "witness has an anchor but the database has no batch"})
    for b in batches:
        checked += 1
        n_before = len(problems)
        leaf_hashes = [l["hash"] for l in b["leaves"]]
        if merkle_root(leaf_hashes) != b["root"] or batch_hash(b) != b["batchHash"] or b["count"] != len(b["leaves"]):
            problems.append({"bucket": b["bucket"], "kind": "BATCH_TAMPERED", "detail": "batch document is not self-consistent"})
        if prev is not None and b["prevBatchHash"] != prev["batchHash"]:
            problems.append({"bucket": b["bucket"], "kind": "BATCH_CHAIN_BROKEN", "detail": "prevBatchHash does not match the previous batch"})
        prev = b
        if witness is not None and witness_ok:
            a = anchors.get(b["bucket"])
            if a is None:
                problems.append({"bucket": b["bucket"], "kind": "WITNESS_MISSING", "detail": "bucket was never anchored (or anchor lost)"})
            elif a["batchHash"] != b["batchHash"] or a["root"] != b["root"]:
                problems.append({"bucket": b["bucket"], "kind": "WITNESS_MISMATCH", "expected": a["root"], "found": b["root"],
                                 "detail": "database batch differs from what the witness holds"})
        in_bucket = {(e["recordId"], e["seq"]): e for e in store.events.find({"bucket": b["bucket"]})}
        leaf_keys = set()
        for l in b["leaves"]:
            key = (l["recordId"], l["seq"]); leaf_keys.add(key)
            ev = in_bucket.get(key)
            if ev is None:
                problems.append({"bucket": b["bucket"], "kind": "MISSING", "recordId": l["recordId"], "seq": l["seq"], "expected": l["hash"],
                                 "detail": "event is listed in the sealed batch but not in the database"})
            else:
                actual = event_hash(ev)
                if actual != l["hash"] or ev["entryHash"] != l["hash"]:
                    problems.append({"bucket": b["bucket"], "kind": "MODIFIED", "recordId": l["recordId"], "seq": l["seq"], "expected": l["hash"],
                                     "found": actual, "docId": str(ev["_id"]), "detail": "event content differs from the sealed fingerprint"})
        for key, ev in in_bucket.items():
            if key not in leaf_keys:
                problems.append({"bucket": b["bucket"], "kind": "EXTRA", "recordId": key[0], "seq": key[1], "found": ev["entryHash"],
                                 "docId": str(ev["_id"]), "detail": "event is in the database but was not in the sealed batch"})
        if len(problems) == n_before:
            ok_batches += 1
    sealed = db_buckets
    unsealed = sorted(b for b in store.events.distinct("bucket") if b not in sealed)
    return {"checked": checked, "ok": ok_batches, "problems": problems, "witnessReachable": witness_ok or witness is None,
            "unsealedBuckets": unsealed}


def verify_all(store, witness, last_n=None, bucket=None):
    """Layer 1 (chains) + Layer 2 (batches vs witness) in one report."""
    started = clock.now_iso()
    l1 = verify_chains(store)
    l2 = verify_batches(store, witness, last_n=last_n, bucket=bucket)
    ok = not l1["issues"] and not l2["problems"] and l2["witnessReachable"]
    return {"ok": ok, "startedAt": started, "finishedAt": clock.now_iso(), "layer1": l1, "layer2": l2}


def prove_event(store, witness, record_id, seq):
    """Inclusion proof: show that one event is part of a witnessed batch, without revealing the others."""
    ev = store.events.find_one({"recordId": record_id, "seq": seq})
    if ev is None:
        return {"ok": False, "error": "event not found"}
    b = store.batches.find_one({"bucket": ev["bucket"]})
    if b is None:
        return {"ok": False, "error": "bucket not sealed yet"}
    hashes = [l["hash"] for l in b["leaves"]]
    idx = next((i for i, l in enumerate(b["leaves"]) if l["recordId"] == record_id and l["seq"] == seq), None)
    if idx is None:
        return {"ok": False, "error": "event is not a leaf of the sealed batch"}
    proof = merkle_proof(hashes, idx)
    anchor = witness.get(b["bucket"]) if witness else None
    root = anchor["root"] if anchor else b["root"]
    return {"ok": verify_proof(event_hash(ev), proof, root), "bucket": b["bucket"], "leafHash": event_hash(ev),
            "proofSteps": len(proof), "root": root, "rootFrom": "witness" if anchor else "database"}
