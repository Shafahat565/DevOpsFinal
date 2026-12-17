"""Merkle inclusion proof for one event.   python scripts/prove.py demo-co/FO-04/vm-dev-02 1"""
import sys
from _common import setup, banner

store, witness, s, done = setup()
from cvf.integrity import verifier
rid, seq = (sys.argv[1], int(sys.argv[2])) if len(sys.argv) > 2 else (f"{s.project}/FO-02/account-budget", 1)
r = verifier.prove_event(store, witness, rid, seq)
banner(f"Proof for {rid} #{seq}")
print(" ", r)
