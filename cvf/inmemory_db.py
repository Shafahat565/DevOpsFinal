"""
A tiny in-memory stand-in for the part of PyMongo that ChainVault FinOps uses.

It exists ONLY so the unit tests can run on a laptop without a MongoDB server.
It is not a MongoDB replacement: no change streams, no real transactions
(a transaction here is "snapshot, run, roll back on error"), and only a subset
of query and aggregation operators.  The real app always uses real PyMongo.
"""
import copy, itertools, json, re, sys, types, uuid

_MISSING = object()
_SERVERS = {}


# ------------------------------------------------------------------ errors
# When real PyMongo is installed, reuse ITS exception classes so that `except DuplicateKeyError` in the
# application code catches what this stand-in raises. Without PyMongo, define look-alikes.
try:
    from pymongo.errors import (PyMongoError, DuplicateKeyError, ConnectionFailure,
                                ServerSelectionTimeoutError, OperationFailure, WriteError)
except ImportError:
    class PyMongoError(Exception): pass
    class DuplicateKeyError(PyMongoError): pass
    class ConnectionFailure(PyMongoError): pass
    class ServerSelectionTimeoutError(ConnectionFailure): pass
    class OperationFailure(PyMongoError):
        def __init__(self, msg="", code=None):
            super().__init__(msg); self.code = code
    class WriteError(OperationFailure): pass
ASCENDING, DESCENDING = 1, -1


class ObjectId:
    def __init__(self, v=None): self._v = v or uuid.uuid4().hex[:24]
    def __str__(self): return self._v
    def __repr__(self): return f"ObjectId('{self._v}')"
    def __eq__(self, o): return isinstance(o, ObjectId) and o._v == self._v
    def __hash__(self): return hash(self._v)


class WriteConcern:
    def __init__(self, w=None, wtimeout=None, j=None): self.w = w
class ReadConcern:
    def __init__(self, level=None): self.level = level
class ReadPreference:
    PRIMARY = "primary"; SECONDARY_PREFERRED = "secondaryPreferred"; SECONDARY = "secondary"


# ------------------------------------------------------------------ helpers
def _get(doc, path):
    cur = doc
    for p in path.split("."):
        if isinstance(cur, dict) and p in cur: cur = cur[p]
        else: return _MISSING
    return cur

def _set(doc, path, value):
    parts = path.split("."); cur = doc
    for p in parts[:-1]:
        cur = cur.setdefault(p, {})
    cur[parts[-1]] = value

def _eq(val, v):
    if val is _MISSING: return v is None
    if isinstance(val, list) and not isinstance(v, list): return v in val
    return val == v

def _cmp(val, arg, op):
    if val is _MISSING or val is None or arg is None: return False
    try:
        return {"$gt": val > arg, "$gte": val >= arg, "$lt": val < arg, "$lte": val <= arg}[op]
    except TypeError:
        return False

def _match(doc, filt):
    for k, v in (filt or {}).items():
        if k == "$and":
            if not all(_match(doc, f) for f in v): return False
        elif k == "$or":
            if not any(_match(doc, f) for f in v): return False
        elif k == "$nor":
            if any(_match(doc, f) for f in v): return False
        else:
            val = _get(doc, k)
            if isinstance(v, dict) and v and all(str(x).startswith("$") for x in v):
                for op, arg in v.items():
                    if op == "$eq": ok = _eq(val, arg)
                    elif op == "$ne": ok = not _eq(val, arg)
                    elif op in ("$gt", "$gte", "$lt", "$lte"): ok = _cmp(val, arg, op)
                    elif op == "$in": ok = any(_eq(val, x) for x in arg)
                    elif op == "$nin": ok = not any(_eq(val, x) for x in arg)
                    elif op == "$exists": ok = (val is not _MISSING) == bool(arg)
                    elif op == "$regex": ok = val is not _MISSING and re.search(arg, str(val)) is not None
                    else: raise NotImplementedError(f"fake: operator {op}")
                    if not ok: return False
            elif not _eq(val, v): return False
    return True

def _skey(v):
    if v is _MISSING or v is None: return (0, 0)
    if isinstance(v, bool): return (1, int(v))
    if isinstance(v, (int, float)): return (1, v)
    if isinstance(v, str): return (2, v)
    return (3, str(v))

def _sort(docs, spec):
    if isinstance(spec, str): spec = [(spec, 1)]
    for field, d in reversed(list(spec)):
        docs = sorted(docs, key=lambda x: _skey(_get(x, field)), reverse=(d == -1))
    return docs

def _project(doc, proj):
    if not proj: return doc
    incl = {k for k, v in proj.items() if v and k != "_id"}
    out = {}
    if incl:
        for k in incl:
            v = _get(doc, k)
            if v is not _MISSING: _set(out, k, copy.deepcopy(v))
        if proj.get("_id", 1) and "_id" in doc: out["_id"] = doc["_id"]
    else:
        out = {k: v for k, v in doc.items() if proj.get(k, 1)}
    return out

def _expr(doc, e):
    if isinstance(e, str) and e.startswith("$"):
        v = _get(doc, e[1:]); return None if v is _MISSING else v
    return e


# ------------------------------------------------------------------ $jsonSchema subset
def _type_ok(v, t):
    if isinstance(t, list): return any(_type_ok(v, x) for x in t)
    if t == "string": return isinstance(v, str)
    if t in ("int", "long"): return isinstance(v, int) and not isinstance(v, bool)
    if t in ("double", "decimal"): return isinstance(v, float)
    if t == "number": return isinstance(v, (int, float)) and not isinstance(v, bool)
    if t == "object": return isinstance(v, dict)
    if t == "array": return isinstance(v, list)
    if t == "bool": return isinstance(v, bool)
    if t == "null": return v is None
    return True

def _schema_ok(v, sc):
    if "bsonType" in sc and not _type_ok(v, sc["bsonType"]): return False
    if "enum" in sc and v not in sc["enum"]: return False
    if isinstance(v, str):
        if "minLength" in sc and len(v) < sc["minLength"]: return False
        if "pattern" in sc and not re.search(sc["pattern"], v): return False
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        if "minimum" in sc and v < sc["minimum"]: return False
        if "maximum" in sc and v > sc["maximum"]: return False
    if isinstance(v, dict):
        for r in sc.get("required", []):
            if r not in v: return False
        for k, sub in sc.get("properties", {}).items():
            if k in v and not _schema_ok(v[k], sub): return False
    return True


# ------------------------------------------------------------------ cursor / results
class _Res:
    def __init__(self, **kw): self.__dict__.update(kw)

class Cursor:
    def __init__(self, coll, filt, proj=None, sort=None, limit=0, skip=0):
        self._c, self._f, self._p, self._s, self._l, self._k = coll, filt, proj, sort, limit, skip
        self._it = None
    def sort(self, key, direction=1):
        self._s = [(key, direction)] if isinstance(key, str) else list(key); return self
    def limit(self, n): self._l = n; return self
    def skip(self, n): self._k = n; return self
    def hint(self, h): return self
    def batch_size(self, n): return self
    def close(self): pass
    def explain(self): return {"executionStats": {"executionSuccess": True, "note": "fake"}}
    def _docs(self):
        docs = [d for d in self._c._docs if _match(d, self._f)]
        if self._s: docs = _sort(docs, self._s)
        if self._k: docs = docs[self._k:]
        if self._l: docs = docs[:self._l]
        return [copy.deepcopy(_project(d, self._p)) for d in docs]
    def __iter__(self):
        self._it = iter(self._docs()); return self
    def __next__(self):
        if self._it is None: self._it = iter(self._docs())
        return next(self._it)
    def __enter__(self): return self
    def __exit__(self, *a): return False


# ------------------------------------------------------------------ collection
class Collection:
    def __init__(self, db, name):
        self.database, self.name = db, name
        self._docs, self._indexes, self.validator = [], {"_id_": ([("_id", 1)], True)}, None
    full_name = property(lambda s: f"{s.database.name}.{s.name}")
    def with_options(self, **kw): return self
    # --- internals
    def _validate(self, doc):
        if self.validator and "$jsonSchema" in self.validator:
            if not _schema_ok(doc, self.validator["$jsonSchema"]):
                raise WriteError("Document failed validation", code=121)
    def _check_unique(self, doc, skip=None):
        for name, (keys, uniq) in self._indexes.items():
            if not uniq: continue
            kt = tuple(None if _get(doc, f) is _MISSING else _get(doc, f) for f, _ in keys)
            for other in self._docs:
                if other is skip: continue
                if tuple(None if _get(other, f) is _MISSING else _get(other, f) for f, _ in keys) == kt:
                    raise DuplicateKeyError(f"E11000 duplicate key error index: {name} dup key: {kt}")
    # --- writes
    def insert_one(self, document, session=None, **kw):
        if "_id" not in document: document["_id"] = ObjectId()
        d = copy.deepcopy(document)
        self._validate(d); self._check_unique(d)
        self._docs.append(d)
        return _Res(inserted_id=d["_id"], acknowledged=True)
    def insert_many(self, documents, ordered=True, session=None, **kw):
        ids = [self.insert_one(x).inserted_id for x in documents]
        return _Res(inserted_ids=ids, acknowledged=True)
    def _apply(self, d, update, inserting=False):
        for op, spec in update.items():
            if op == "$set":
                for k, v in spec.items(): _set(d, k, copy.deepcopy(v))
            elif op == "$setOnInsert":
                if inserting:
                    for k, v in spec.items(): _set(d, k, copy.deepcopy(v))
            elif op == "$unset":
                for k in spec: d.pop(k, None)
            elif op == "$inc":
                for k, v in spec.items():
                    cur = _get(d, k); _set(d, k, (0 if cur is _MISSING else cur) + v)
            elif op == "$push":
                for k, v in spec.items():
                    cur = _get(d, k)
                    if cur is _MISSING: _set(d, k, [v])
                    else: cur.append(v)
            else: raise NotImplementedError(f"fake: update operator {op}")
    def update_one(self, filt, update, upsert=False, session=None, **kw): return self._update(filt, update, upsert, False)
    def update_many(self, filt, update, upsert=False, session=None, **kw): return self._update(filt, update, upsert, True)
    def _update(self, filt, update, upsert, many):
        targets = [d for d in self._docs if _match(d, filt)]
        if not many: targets = targets[:1]
        modified = 0
        for d in targets:
            new = copy.deepcopy(d); self._apply(new, update)
            self._validate(new); self._check_unique(new, skip=d)
            if new != d: modified += 1
            d.clear(); d.update(new)
        if not targets and upsert:
            new = {k: v for k, v in filt.items() if not k.startswith("$") and not isinstance(v, dict)}
            self._apply(new, update, inserting=True)
            if "_id" not in new: new["_id"] = ObjectId()
            self._validate(new); self._check_unique(new); self._docs.append(new)
            return _Res(matched_count=0, modified_count=0, upserted_id=new["_id"])
        return _Res(matched_count=len(targets), modified_count=modified, upserted_id=None)
    def replace_one(self, filt, repl, upsert=False, session=None, **kw):
        for d in self._docs:
            if _match(d, filt):
                new = copy.deepcopy(repl); new["_id"] = d["_id"]
                self._validate(new); self._check_unique(new, skip=d)
                d.clear(); d.update(new)
                return _Res(matched_count=1, modified_count=1, upserted_id=None)
        if upsert:
            self.insert_one(dict(repl)); return _Res(matched_count=0, modified_count=0, upserted_id=1)
        return _Res(matched_count=0, modified_count=0, upserted_id=None)
    def delete_one(self, filt, session=None, **kw):
        for i, d in enumerate(self._docs):
            if _match(d, filt): del self._docs[i]; return _Res(deleted_count=1)
        return _Res(deleted_count=0)
    def delete_many(self, filt, session=None, **kw):
        keep = [d for d in self._docs if not _match(d, filt)]
        n = len(self._docs) - len(keep); self._docs[:] = keep
        return _Res(deleted_count=n)
    # --- reads
    def find(self, filter=None, projection=None, sort=None, limit=0, skip=0, session=None, **kw):
        return Cursor(self, filter or {}, projection, sort, limit, skip)
    def find_one(self, filter=None, projection=None, sort=None, session=None, **kw):
        for d in Cursor(self, filter or {}, projection, sort, 1): return d
        return None
    def count_documents(self, filter=None, session=None, **kw):
        return sum(1 for d in self._docs if _match(d, filter or {}))
    def estimated_document_count(self, **kw): return len(self._docs)
    def distinct(self, key, filter=None, session=None, **kw):
        out = []
        for d in self._docs:
            if _match(d, filter or {}):
                v = _get(d, key)
                if v is not _MISSING and v not in out: out.append(v)
        return out
    def aggregate(self, pipeline, session=None, **kw):
        docs = [copy.deepcopy(d) for d in self._docs]
        for stage in pipeline:
            (op, spec), = stage.items()
            if op == "$match": docs = [d for d in docs if _match(d, spec)]
            elif op == "$sort": docs = _sort(docs, list(spec.items()))
            elif op == "$limit": docs = docs[:spec]
            elif op == "$skip": docs = docs[spec:]
            elif op == "$count": docs = [{spec: len(docs)}]
            elif op == "$project":
                out = []
                for d in docs:
                    o = {} if spec.get("_id", 1) == 0 else ({"_id": d["_id"]} if "_id" in d else {})
                    for k, v in spec.items():
                        if k == "_id": continue
                        if v == 1: 
                            x = _get(d, k)
                            if x is not _MISSING: o[k] = x
                        elif isinstance(v, str) and v.startswith("$"): o[k] = _expr(d, v)
                    out.append(o)
                docs = out
            elif op == "$unwind":
                path, keep = (spec, False) if isinstance(spec, str) else (spec["path"], spec.get("preserveNullAndEmptyArrays", False))
                out = []
                for d in docs:
                    v = _get(d, path[1:])
                    if isinstance(v, list) and v:
                        for x in v:
                            n = copy.deepcopy(d); _set(n, path[1:], x); out.append(n)
                    elif keep: out.append(d)
                docs = out
            elif op == "$lookup":
                other = self.database[spec["from"]]
                for d in docs:
                    lv = _get(d, spec["localField"]); lv = None if lv is _MISSING else lv
                    d[spec["as"]] = [copy.deepcopy(x) for x in other._docs if _eq(_get(x, spec["foreignField"]), lv)]
            elif op == "$group":
                docs = self._group(docs, spec)
            else: raise NotImplementedError(f"fake: stage {op}")
        return iter(docs)
    @staticmethod
    def _group(docs, spec):
        groups = {}
        def gid(d):
            i = spec["_id"]
            if isinstance(i, dict): return {k: _expr(d, v) for k, v in i.items()}
            return _expr(d, i)
        for d in docs:
            key = gid(d); hk = json.dumps(key, sort_keys=True, default=str)
            g = groups.setdefault(hk, {"_id": key, "_n": {}, "_s": {}})
            for f, acc in spec.items():
                if f == "_id": continue
                (op, e), = acc.items(); v = _expr(d, e)
                if op == "$sum":
                    if isinstance(v, (int, float)) and not isinstance(v, bool): g["_s"][f] = g["_s"].get(f, 0) + v
                    else: g["_s"].setdefault(f, 0)
                elif op == "$avg":
                    if isinstance(v, (int, float)): g["_s"][f] = g["_s"].get(f, 0) + v; g["_n"][f] = g["_n"].get(f, 0) + 1
                elif op == "$min":
                    if v is not None: g["_s"][f] = v if f not in g["_s"] else min(g["_s"][f], v)
                elif op == "$max":
                    if v is not None: g["_s"][f] = v if f not in g["_s"] else max(g["_s"][f], v)
                elif op == "$first": g["_s"].setdefault(f, v)
                elif op == "$last": g["_s"][f] = v
                elif op == "$push": g["_s"].setdefault(f, []).append(v)
                elif op == "$addToSet":
                    lst = g["_s"].setdefault(f, [])
                    if v not in lst: lst.append(v)
                else: raise NotImplementedError(f"fake: accumulator {op}")
        out = []
        for g in groups.values():
            o = {"_id": g["_id"]}
            for f, v in g["_s"].items(): o[f] = v / g["_n"][f] if f in g["_n"] else v
            out.append(o)
        return out
    # --- indexes
    def create_index(self, keys, unique=False, name=None, **kw):
        if isinstance(keys, str): keys = [(keys, 1)]
        name = name or "_".join(f"{f}_{d}" for f, d in keys)
        self._indexes[name] = (list(keys), bool(unique))
        if unique:
            seen = set()
            for d in self._docs:
                kt = tuple(None if _get(d, f) is _MISSING else _get(d, f) for f, _ in keys)
                if kt in seen: raise DuplicateKeyError("E11000 duplicate key building index")
                seen.add(kt)
        return name
    def index_information(self):
        return {n: {"key": k, "unique": u} for n, (k, u) in self._indexes.items()}
    def drop(self): self._docs.clear()
    def watch(self, *a, **kw): raise NotImplementedError("fake: change streams are not supported")


# ------------------------------------------------------------------ database / client
class Database:
    def __init__(self, server, name):
        self._server, self.name, self._colls = server, name, {}
        self.commands = []
    def __getitem__(self, n):
        if n not in self._colls: self._colls[n] = Collection(self, n)
        return self._colls[n]
    __getattr__ = lambda self, n: self[n] if not n.startswith("_") else object.__getattribute__(self, n)
    def get_collection(self, n, **kw): return self[n]
    def create_collection(self, n, validator=None, **kw):
        if n in self._colls: raise OperationFailure("collection already exists", 48)
        c = self[n]; c.validator = validator; return c
    def list_collection_names(self): return list(self._colls)
    def drop_collection(self, n): self._colls.pop(n, None)
    def command(self, cmd, value=1, **kw):
        self.commands.append((cmd, value, kw))
        if cmd == "collMod": self[value].validator = kw.get("validator")
        return {"ok": 1}
    def watch(self, *a, **kw): raise NotImplementedError("fake: change streams are not supported")

class Session:
    def __init__(self, client): self._client = client
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def with_transaction(self, callback, **kw):
        snap = self._client._server.snapshot()
        try:
            return callback(self)
        except BaseException:
            self._client._server.restore(snap); raise
    def end_session(self): pass

class _Server:
    def __init__(self): self.dbs = {}
    def snapshot(self):
        return {(d, c): (copy.deepcopy(coll._docs)) for d, db in self.dbs.items() for c, coll in db._colls.items()}
    def restore(self, snap):
        for (d, c), docs in snap.items(): self.dbs[d][c]._docs[:] = docs

class MongoClient:
    def __init__(self, uri="mongodb://localhost", *a, **kw):
        self._server = _SERVERS.setdefault(uri, _Server())
        self.admin = self["admin"]
    def __getitem__(self, name):
        if name not in self._server.dbs: self._server.dbs[name] = Database(self._server, name)
        return self._server.dbs[name]
    def get_database(self, name, **kw): return self[name]
    def start_session(self, **kw): return Session(self)
    def list_database_names(self): return list(self._server.dbs)
    def drop_database(self, name): self._server.dbs.pop(name, None)
    def close(self): pass


def reset():
    _SERVERS.clear()

def clone_server(src_uri, dst_uri):
    """Copy a fake server (used to make a 'delayed replica' with older data)."""
    src = _SERVERS[src_uri]; dst = _Server()
    for dname, db in src.dbs.items():
        nd = Database(dst, dname); dst.dbs[dname] = nd
        for cname, c in db._colls.items():
            nc = nd[cname]; nc._docs = copy.deepcopy(c._docs); nc._indexes = dict(c._indexes); nc.validator = c.validator
    _SERVERS[dst_uri] = dst

def install():
    """Register this module as 'pymongo' (+ submodules) when real PyMongo is absent."""
    me = sys.modules[__name__]
    pm = types.ModuleType("pymongo")
    for n in ("MongoClient", "ASCENDING", "DESCENDING", "ReadPreference"): setattr(pm, n, getattr(me, n))
    err = types.ModuleType("pymongo.errors")
    for n in ("PyMongoError", "DuplicateKeyError", "WriteError", "OperationFailure", "ConnectionFailure", "ServerSelectionTimeoutError"):
        setattr(err, n, getattr(me, n))
    wc = types.ModuleType("pymongo.write_concern"); wc.WriteConcern = WriteConcern
    rc = types.ModuleType("pymongo.read_concern"); rc.ReadConcern = ReadConcern
    pm.errors, pm.write_concern, pm.read_concern = err, wc, rc
    sys.modules.update({"pymongo": pm, "pymongo.errors": err, "pymongo.write_concern": wc, "pymongo.read_concern": rc})
