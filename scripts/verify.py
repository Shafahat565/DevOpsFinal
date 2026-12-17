"""Check the database against the witness.   python scripts/verify.py [--last N] [--json]"""
import argparse, json, sys
from _common import setup, banner

ap = argparse.ArgumentParser(); ap.add_argument("--last", type=int); ap.add_argument("--json", action="store_true")
a = ap.parse_args()
store, witness, s, done = setup()
from cvf.integrity import verifier
rep = verifier.verify_all(store, witness, last_n=a.last)
if a.json:
    print(json.dumps(rep, indent=2, default=str)); sys.exit(0 if rep["ok"] else 1)
banner("Verification report")
l1, l2 = rep["layer1"], rep["layer2"]
print(f"  Layer 1 (hash chains): {l1['chains']} chains, {l1['events']} events, {len(l1['issues'])} issue(s)")
print(f"  Layer 2 (witness):     {l2['checked']} batches checked, {l2['ok']} fully OK, {len(l2['problems'])} problem(s), witness reachable: {l2['witnessReachable']}")
for i in l1["issues"]: print(f"    L1 {i['problem']:<12} {i['recordId']} #{i['seq']}  {i['detail']}")
for p in l2["problems"]: print(f"    L2 {p['kind']:<12} {p.get('recordId', p['bucket'])} #{p.get('seq', '')}  {p['detail']}")
if l2["unsealedBuckets"]: print(f"  note: {len(l2['unsealedBuckets'])} minute(s) not sealed yet (protected by Layer 1 only): {l2['unsealedBuckets'][:3]}")
print("\n  RESULT:", "ALL OK" if rep["ok"] else "PROBLEMS FOUND")
sys.exit(0 if rep["ok"] else 1)
