"""Write an offsite backup (JSON lines + checksums).   python scripts/backup.py"""
from _common import setup, banner

store, witness, s, done = setup()
from cvf.integrity import backup
folder, m = backup.make_backup(store, s.backup_dir)
banner(f"Backup written to {folder}")
for fn, meta in m["files"].items(): print(f"  {fn:<16} {meta['documents']:>6} documents  sha256 {meta['sha256'][:16]}…")
