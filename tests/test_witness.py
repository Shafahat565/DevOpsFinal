import json, urllib.request, urllib.error


def raw(method, url, token=None, body=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None, method=method,
                                 headers={"X-Witness-Token": token or "", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=3) as r: return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read())


def test_tokens_and_idempotence(witness):
    a = {"bucket": "2026-11-11T12:00", "batchHash": "a" * 64, "root": "b" * 64, "count": 3, "prevBatchHash": "0" * 64}
    assert raw("POST", witness.base + "/anchor", "rt", a)[0] == 401            # read token cannot write
    assert raw("POST", witness.base + "/anchor", "wt", a)[0] == 201
    assert raw("POST", witness.base + "/anchor", "wt", a)[0] == 200            # same data again: harmless
    assert raw("POST", witness.base + "/anchor", "wt", dict(a, batchHash="c" * 64))[0] == 409   # different data: refused
    assert raw("GET", witness.base + "/anchors", "nope")[0] == 401
    code, row = raw("GET", witness.base + "/anchor/2026-11-11T12:00", "rt")
    assert code == 200 and row["batchHash"] == "a" * 64
    assert witness.check_receipt(row) and not witness.check_receipt(dict(row, root="d" * 64))
    assert raw("GET", witness.base + "/anchor/1999-01-01T00:00", "rt")[0] == 404
