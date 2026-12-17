"""Create collections, validators, indexes and demo users.   python scripts/init_db.py"""
from _common import setup, banner

store, witness, s, done = setup()
banner(f"Initialising database '{s.db_name}'")
for line in __import__("cvf.schema", fromlist=["init_db"]).init_db(store):
    print(" ", line)
print("\nDone. Demo logins: analyst/analyst123, reviewer/reviewer123, admin/admin123")
