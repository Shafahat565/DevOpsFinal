"""Layer 2, writer side: every minute, fingerprint all events of the minute and anchor the fingerprint in the witness."""
from datetime import timedelta

from .. import clock
from ..hashing import GENESIS, canonical_json, merkle_root, sha256_hex
from .witness_client import WitnessUnavailable


def batch_hash(b):
    return sha256_hex(canonical_json({"bucket": b["bucket"], "count": b["count"], "root": b["root"], "prevBatchHash": b["prevBatchHash"]}))


def build_batch(events, bucket, prev_batch_hash):
    events = sorted(events, key=lambda e: (e["recordId"], e["seq"]))
    leaves = [{"recordId": e["recordId"], "seq": e["seq"], "hash": e["entryHash"]} for e in events]
    b = {"bucket": bucket, "count": len(leaves), "root": merkle_root([l["hash"] for l in leaves]), "leaves": leaves,
         "prevBatchHash": prev_batch_hash, "sealedAt": clock.now_iso()}
    b["batchHash"] = batch_hash(b)
    return b


def _closed(bucket, grace):
    return clock.now() >= clock.parse_bucket(bucket) + timedelta(minutes=1, seconds=grace)


def seal_due(store, witness, grace=5, force=False):
    """Seal every finished, not-yet-sealed minute; then (re)try to anchor batches that have no receipt."""
    sealed_buckets = set(store.batches.distinct("bucket"))
    todo = sorted(b for b in store.events.distinct("bucket") if b not in sealed_buckets and (force or _closed(b, grace)))
    results = []
    for bucket in todo:
        last = store.batches.find_one({}, sort=[("bucket", -1)])
        prev = last["batchHash"] if last else GENESIS
        batch = build_batch(list(store.events.find({"bucket": bucket})), bucket, prev)
        store.batches.insert_one(batch)
        results.append({"bucket": bucket, "count": batch["count"], "root": batch["root"], "anchored": False})
    results_by_bucket = {r["bucket"]: r for r in results}
    for batch in store.batches.find({}).sort("bucket", 1):
        if store.receipts.count_documents({"bucket": batch["bucket"]}):
            continue
        try:
            rec = witness.anchor(batch)
        except WitnessUnavailable as e:
            results_by_bucket.setdefault(batch["bucket"], {"bucket": batch["bucket"], "count": batch["count"], "root": batch["root"]})["error"] = str(e)
            continue
        store.receipts.insert_one({"bucket": batch["bucket"], "batchHash": batch["batchHash"], "signature": rec["signature"], "receivedAt": rec["receivedAt"]})
        results_by_bucket.setdefault(batch["bucket"], {"bucket": batch["bucket"], "count": batch["count"], "root": batch["root"]})["anchored"] = True
    return sorted(results_by_bucket.values(), key=lambda r: r["bucket"])
