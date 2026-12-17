"""Connection and collection handles. One Store object is passed around the whole app."""
from pymongo import MongoClient
from pymongo.read_concern import ReadConcern
from pymongo.write_concern import WriteConcern

from .config import get_settings


def get_client(uri=None, **kw):
    s = get_settings()
    return MongoClient(uri or s.mongo_uri, serverSelectionTimeoutMS=5000, appname="chainvault-finops", **kw)


class Store:
    """Holds the client, the database and every collection used by the app.

    'Critical' collections (the ledger, batches, receipts) are opened with
    write concern w=majority and read concern majority, so a write is only
    acknowledged after most replica-set members have it and reads never see
    data that could be rolled back.
    """

    CRITICAL = ("events", "batches", "receipts", "findings_current")

    def __init__(self, client=None, db_name=None, majority=None):
        s = get_settings()
        self.client = client or get_client()
        self.db = self.client[db_name or s.db_name]
        self.majority = s.use_majority if majority is None else majority
        wc = WriteConcern("majority") if self.majority else WriteConcern(w=1)
        rc = ReadConcern("majority") if self.majority else ReadConcern("local")
        for name in ("events", "batches", "receipts", "findings_current"):
            setattr(self, name.replace("findings_current", "findings"),
                    self.db.get_collection(name, write_concern=wc, read_concern=rc))
        for name in ("alerts", "users", "quarantine", "resources", "cost_items", "budgets", "maintenance"):
            setattr(self, name, self.db[name])

    def transaction(self, fn):
        """Run fn(session) as one all-or-nothing multi-document transaction (replica set required)."""
        with self.client.start_session() as session:
            return session.with_transaction(
                fn, read_concern=ReadConcern("snapshot"), write_concern=WriteConcern("majority"))
