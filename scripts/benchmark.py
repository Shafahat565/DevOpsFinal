"""Four small experiments for the report.   python scripts/benchmark.py [--compute-only] [--events 2000]

 E1 write cost            insert_one  vs  append_event (find last + hash + insert), w=1 vs w=majority
 E2 sealing cost          Merkle root for 100 / 1 000 / 10 000 / 100 000 leaves (pure computation) + sealing a real batch
 E3 verification cost     time to verify N events (Layer 1 + Layer 2)
 E4 recovery cost         surgical recovery of 1% damaged records vs restoring everything
"""
import argparse, os, statistics, tempfile, time
from _common import setup, banner

ap = argparse.ArgumentParser(); ap.add_argument("--compute-only", action="store_true"); ap.add_argument("--events", type=int, default=2000)
ap.add_argument("--fake", action="store_true", help="smoke test with the in-memory stand-in (numbers are NOT meaningful)")
a = ap.parse_args()
from _common import ROOT
import sys
from cvf.hashing import merkle_root, sha256_hex
banner("E2a  Merkle root computation time (pure CPU, no database)")
print(f"  {'leaves':>9} {'time (ms)':>11} {'per leaf (us)':>14}")
for n in (100, 1_000, 10_000, 100_000):
    leaves = [sha256_hex(str(i)) for i in range(n)]
    t = time.perf_counter(); merkle_root(leaves); dt = (time.perf_counter() - t) * 1000
    print(f"  {n:>9,} {dt:>11.1f} {dt * 1000 / n:>14.2f}")
if a.compute_only:
    raise SystemExit(0)

store, witness, s, done = setup(fake=a.fake)
from cvf.db import Store
from cvf.integrity import backup, recovery, sealer, verifier
from cvf.ledger import append_event, make_event
from cvf.schema import init_db
from cvf import clock
bench = Store(store.client, db_name=s.db_name + "_bench", majority=store.majority)
bench.db.client.drop_database(bench.db.name) if hasattr(bench.db.client, "drop_database") else None
init_db(bench)
N = a.events
payload = {"project": "b", "rule": "FO-04", "stage": "Optimize", "severity": "High", "resource": "x", "detail": "d", "monthlySaving": 1.0}


def timed(fn, n):
    xs = []
    for i in range(n):
        t = time.perf_counter(); fn(i); xs.append((time.perf_counter() - t) * 1000)
    return statistics.mean(xs), statistics.quantiles(xs, n=20)[18] if len(xs) >= 20 else max(xs)


banner(f"E1  Write cost ({min(N, 300)} writes each)")
raw = Store(store.client, db_name=s.db_name + "_bench", majority=False)
m, p = timed(lambda i: raw.events.insert_one(make_event(f"b/raw/{i}", 1, "FINDING_RAISED", payload, "bench", "0" * 64)), min(N, 300)); print(f"  raw insert_one, w=1             mean {m:.2f} ms   p95 {p:.2f} ms")
m, p = timed(lambda i: append_event(raw, f"b/ae1/{i}", "FINDING_RAISED", payload, "bench"), min(N, 300)); print(f"  append_event (hash+chain), w=1  mean {m:.2f} ms   p95 {p:.2f} ms")
m, p = timed(lambda i: append_event(bench, f"b/aem/{i}", "FINDING_RAISED", payload, "bench"), min(N, 300)); print(f"  append_event, w=majority        mean {m:.2f} ms   p95 {p:.2f} ms")

banner(f"E2b  Seal everything written so far ({N} new events plus the E1 writes)")
for i in range(N): append_event(raw, f"b/seal/{i}", "FINDING_RAISED", payload, "bench")
clock.set_clock(lambda: __import__("datetime").datetime.now(__import__("datetime").timezone.utc) + __import__("datetime").timedelta(minutes=5))
t = time.perf_counter(); res = sealer.seal_due(bench, witness, 0, force=True); print(f"  sealed {sum(r['count'] for r in res)} events in {(time.perf_counter() - t) * 1000:.0f} ms (incl. witness round-trip)")

banner("E3  Verification time")
t = time.perf_counter(); rep = verifier.verify_all(bench, witness); print(f"  verify_all: {(time.perf_counter() - t) * 1000:.0f} ms for {rep['layer1']['events']} events, ok={rep['ok']}")

banner("E4  Recovery: surgical vs restore-everything")
folder, _ = backup.make_backup(bench, tempfile.mkdtemp())
victims = list(bench.events.find({}).limit(max(1, bench.events.estimated_document_count() // 100)))
for v in victims: bench.events.delete_one({"_id": v["_id"]})
t = time.perf_counter(); out = recovery.recover(bench, witness, [recovery.BackupFileSource(folder)]); dt = (time.perf_counter() - t) * 1000
print(f"  surgical: restored {out['restored']} of {bench.events.estimated_document_count()} events in {dt:.0f} ms (ok={out['after']['ok']})")
t = time.perf_counter(); src = recovery.BackupFileSource(folder); n = len(src.index); print(f"  restore-everything would re-read and re-insert all {n} events (reading alone: {(time.perf_counter() - t) * 1000:.0f} ms)")
clock.set_clock(None)
