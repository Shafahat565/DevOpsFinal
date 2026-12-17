"""Watch the ledger with a MongoDB change stream and raise alerts.  Needs a replica set.   python scripts/run_monitor.py"""
from _common import setup, banner

store, witness, s, done = setup()
from cvf.integrity import monitor
banner("Monitor running: any update / delete / drop on events, batches or receipts raises an alert (Ctrl+C to stop)")
try:
    monitor.run_monitor(store)
except KeyboardInterrupt:
    print("stopped")
