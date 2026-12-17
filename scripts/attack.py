"""ATTACK SIMULATOR (for the demo only): behaves like someone with direct database access.

  edit         change a saving in an old finding, leave the hash alone          (Layer 1 and Layer 2 catch it)
  edit-smart   change it AND recompute the hash                                  (only Layer 2 / witness catches it)
  delete-last  delete the last event of a chain                                  (Layer 1 is fooled, Layer 2 catches it)
  insert-fake  insert a forged 'FIXED' event into a sealed minute                (EXTRA)
  wipe         delete the whole ledger (ransomware style)                        (everything MISSING, monitor alert)
"""
import argparse
from _common import setup, banner

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("mode", choices=["edit", "edit-smart", "delete-last", "insert-fake", "wipe"])
a = ap.parse_args()
store, witness, s, done = setup()
from cvf.hashing import GENESIS, event_hash
from cvf.ledger import make_event
P = s.project
banner(f"ATTACK: {a.mode}")
if a.mode in ("edit", "edit-smart"):
    rid = f"{P}/FO-04/vm-dev-02"
    if a.mode == "edit-smart":
        from cvf.integrity.attacks import smart_edit
        smart_edit(store, rid, 1, lambda e: e["payload"].__setitem__("monthlySaving", 9999.0))
        print("  changed monthlySaving of", rid, "to 9999 and repaired every hash and link after it")
    else:
        store.events.update_one({"recordId": rid, "seq": 1}, {"$set": {"payload.monthlySaving": 9999.0}})
        print("  changed monthlySaving of", rid, "to 9999, hashes left untouched")
elif a.mode == "delete-last":
    r = store.events.delete_one({"recordId": f"{P}/FO-02/account-budget", "seq": 1})
    print("  deleted the 'no budget alert' finding:", r.deleted_count, "event")
elif a.mode == "insert-fake":
    anchor = store.batches.find_one({}, sort=[("bucket", 1)])
    ts = anchor["bucket"] + ":01.000Z"
    fake = make_event(f"{P}/FO-99/fake-saving", 1, "FINDING_FIXED", {"project": P, "rule": "FO-99", "detail": "forged"}, "mallory", GENESIS, ts=ts)
    store.events.insert_one(fake); print("  inserted forged event into sealed minute", anchor["bucket"])
else:
    print("  deleted", store.events.delete_many({}).deleted_count, "events")
print("  Now run: python scripts/verify.py")
