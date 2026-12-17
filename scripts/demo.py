"""Guided end-to-end demo of the whole project in one go.

   python scripts/demo.py            # uses your real MongoDB + the witness you started
   python scripts/demo.py --fake     # self-test WITHOUT MongoDB (in-memory stand-in; no change streams)
   python scripts/demo.py --pause    # wait for Enter between steps (good for presenting)
"""
import argparse
from _common import setup, banner

ap = argparse.ArgumentParser(); ap.add_argument("--fake", action="store_true"); ap.add_argument("--pause", action="store_true")
a = ap.parse_args()
store, witness, s, done = setup(fake=a.fake)
import tempfile
from cvf.finops import datagen, scanner
from cvf.hashing import GENESIS, event_hash
from cvf.integrity import backup, recovery, sealer, verifier
from cvf.ledger import make_event
from cvf.schema import init_db
P = s.project
bk = tempfile.mkdtemp() if a.fake else s.backup_dir


def step(t):
    banner(t)
    if a.pause: input("  (press Enter) ")


def show(rep):
    l1, l2 = rep["layer1"], rep["layer2"]
    print(f"  Layer 1: {len(l1['issues'])} issue(s)   Layer 2: {len(l2['problems'])} problem(s) {sorted({p['kind'] for p in l2['problems']})}   => {'ALL OK' if rep['ok'] else 'PROBLEMS FOUND'}")


def seal_and_verify():
    for r in sealer.seal_due(store, witness, 0, force=True): print(f"  sealed {r['bucket']} ({r['count']} events) anchored={r.get('anchored')}")
    rep = verifier.verify_all(store, witness); show(rep); return rep


step("1. Create collections, validators, indexes")
print("  ", len(init_db(store)), "setup actions")
step("2. Load 90 days of demo cloud costs"); print("  ", datagen.generate(store, P))
step("3. First scan: a messy account")
r = scanner.run_scan(store, P, "analyst"); print(f"  score {r['score']}/100, {r['open']} open findings, potential saving ${r['estimatedMonthlySaving']:.0f}/month")
step("4. Engineers apply the quick fixes, scan again")
for line in datagen.apply_fixes(store, P, 1): print("   -", line)
r = scanner.run_scan(store, P, "analyst"); print(f"  score {r['score']}/100, fixed {r['fixed']}, open {r['open']}")
step("5. Seal the minute, anchor it in the witness, verify"); assert seal_and_verify()["ok"]
folder, m = backup.make_backup(store, bk); print("  backup:", folder)

step("6. ATTACK A: edit a saving AND repair every hash after it (smart insider)")
from cvf.integrity.attacks import smart_edit
smart_edit(store, f"{P}/FO-04/vm-dev-02", 1, lambda e: e["payload"].__setitem__("monthlySaving", 9999.0))
rep = verifier.verify_all(store, witness); show(rep)
print("  -> the attacker repaired every hash after the edit, so Layer 1 sees a perfect chain; the witness still catches it:", [(p["kind"], p["recordId"], p["seq"]) for p in rep["layer2"]["problems"]])
step("7. Surgical recovery from the backup")
out = recovery.recover(store, witness, [recovery.BackupFileSource(folder)])
print(f"  restored {out['restored']}, quarantined tampered copies: {store.quarantine.count_documents({})}, after: {'ALL OK' if out['after']['ok'] else 'PROBLEMS'}")

step("8. ATTACK B: delete the 'no budget alert' finding (hide a failed check)")
store.events.delete_one({"recordId": f"{P}/FO-02/account-budget", "seq": 1}); rep = verifier.verify_all(store, witness); show(rep)
out = recovery.recover(store, witness, [recovery.BackupFileSource(folder)]); print(f"  recovered {out['restored']} event, after: {'ALL OK' if out['after']['ok'] else 'PROBLEMS'}")

step("9. ATTACK C: ransomware wipes the whole ledger")
n = store.events.delete_many({}).deleted_count; rep = verifier.verify_all(store, witness); show(rep); print(f"  deleted {n} events")
out = recovery.recover(store, witness, [recovery.BackupFileSource(folder)]); print(f"  recovered {out['restored']} events, after: {'ALL OK' if out['after']['ok'] else 'PROBLEMS'}")

step("10. A proof an auditor can check without trusting us")
print("  ", verifier.prove_event(store, witness, f"{P}/FO-02/account-budget", 1))
banner("Demo finished")
done()
