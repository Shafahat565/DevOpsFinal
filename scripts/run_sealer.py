"""Seal finished minutes and anchor them in the witness.   python scripts/run_sealer.py [--loop] [--force]"""
import argparse, time
from _common import setup, banner

ap = argparse.ArgumentParser(); ap.add_argument("--loop", action="store_true"); ap.add_argument("--interval", type=int, default=30)
ap.add_argument("--force", action="store_true", help="also seal the minute that is still running (demo only)")
a = ap.parse_args()
store, witness, s, done = setup()
from cvf.integrity import sealer
while True:
    res = sealer.seal_due(store, witness, s.seal_grace_seconds, force=a.force)
    for r in res:
        print(f"  sealed {r['bucket']}  events={r['count']}  root={r['root'][:16]}…  anchored={'yes' if r.get('anchored') else 'NO ' + str(r.get('error', ''))}")
    if not a.loop: break
    time.sleep(a.interval)
if not res: print("  nothing to seal")
