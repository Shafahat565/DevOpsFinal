"""Generate 90 days of demo cloud costs.   python scripts/load_demo_data.py [--fix 1|2]"""
import argparse
from _common import setup, banner

ap = argparse.ArgumentParser(); ap.add_argument("--fix", type=int, choices=[1, 2], help="apply fixes instead of loading data")
a = ap.parse_args()
store, witness, s, done = setup()
from cvf.finops import datagen
if a.fix:
    banner(f"Applying fix level {a.fix}")
    for line in datagen.apply_fixes(store, s.project, a.fix): print(" ", line)
else:
    banner("Loading demo data"); print(datagen.generate(store, s.project))
