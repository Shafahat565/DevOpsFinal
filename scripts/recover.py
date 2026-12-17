"""Surgical recovery from the delayed replica and/or the latest backup.   python scripts/recover.py [--no-replica]"""
import argparse
from _common import setup, banner

ap = argparse.ArgumentParser(); ap.add_argument("--no-replica", action="store_true")
a = ap.parse_args()
store, witness, s, done = setup()
from cvf.integrity import backup, recovery
sources = []
folder = recovery.latest_backup(s.backup_dir)
if folder and backup.check_backup(folder)[0]:
    sources.append(recovery.BackupFileSource(folder)); print("  source: backup", folder)
if not a.no_replica:
    try:
        from pymongo import MongoClient
        from cvf.db import Store
        c = MongoClient(s.delayed_uri, serverSelectionTimeoutMS=2000); c.admin.command("ping")
        sources.append(recovery.DelayedReplicaSource(Store(c, s.db_name, majority=False))); print("  source: delayed replica", s.delayed_uri)
    except Exception as e:
        print("  delayed replica not available:", type(e).__name__)
if not sources:
    raise SystemExit("No clean source available (no backup and no delayed replica).")
out = recovery.recover(store, witness, sources)
banner("Recovery report")
for act in out["actions"]: print(f"  {act['problem']:<9} {act.get('recordId', '')} #{act.get('seq', '')}  ->  {act['result']}  {act.get('source', '')}")
print(f"\n  restored {out['restored']}, failed {out['failed']}; verification afterwards: {'ALL OK' if out['after']['ok'] else 'STILL PROBLEMS'}")
