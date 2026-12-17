"""Run the 8 FinOps rules and store the result in the ledger (one transaction).   python scripts/run_scan.py"""
from _common import setup, banner

store, witness, s, done = setup()
from cvf.finops import scanner
r = scanner.run_scan(store, s.project, "cli")
banner(f"Scan #{r['scanNo']} finished")
print(f"  score {r['score']}/100   open {r['open']}   new {r['raised']}   reopened {r['reopened']}   fixed {r['fixed']}")
print(f"  by severity {r['bySeverity']}   by stage {r['byStage']}   potential saving ${r['estimatedMonthlySaving']:.2f}/month")
