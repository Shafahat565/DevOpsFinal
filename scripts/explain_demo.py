"""Show what an index does: same query with and without it, using explain().   python scripts/explain_demo.py [--rows 100000]"""
import argparse, random
from _common import setup, banner

ap = argparse.ArgumentParser(); ap.add_argument("--rows", type=int, default=100_000)
a = ap.parse_args()
store, witness, s, done = setup()
from cvf.db import Store
bench = Store(store.client, db_name=s.db_name + "_bench", majority=False)
col = bench.cost_items
banner(f"Index demo on {a.rows:,} cost rows (database {bench.db.name})")
col.delete_many({})
rnd = random.Random(1)
rows = [{"date": f"2026-{1 + i % 11:02d}-{1 + (i // 11) % 28:02d}", "month": f"2026-{1 + i % 11:02d}", "resourceId": f"res-{i % 400}",
         "service": ("compute", "storage", "network")[i % 3], "project": "demo-co", "costUSD": round(rnd.random() * 9, 2)} for i in range(a.rows)]
for k in range(0, len(rows), 5000): col.insert_many(rows[k:k + 5000])
q = {"project": "demo-co", "date": {"$gte": "2026-10-01", "$lt": "2026-10-08"}, "resourceId": "res-7"}


def run(label, hint=None):
    cur = col.find(q)
    if hint: cur = cur.hint(hint)
    st = cur.explain().get("executionStats", {})
    print(f"  {label:<34} docs examined: {st.get('totalDocsExamined', '?'):>8}   keys examined: {st.get('totalKeysExamined', '?'):>8}   time: {st.get('executionTimeMillis', '?')} ms")


run("1) full collection scan (no index)", [("$natural", 1)])
col.create_index([("project", 1), ("date", 1), ("resourceId", 1)], name="ix_project_date_res")
run("2) with ix_project_date_res", "ix_project_date_res")
print("\n  Rule of thumb: equality fields first (project), then the range field (date); ESR = Equality, Sort, Range.")
