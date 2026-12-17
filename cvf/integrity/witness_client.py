"""Tiny HTTP client for the witness (standard library only)."""
import json
import urllib.error
import urllib.request


class WitnessUnavailable(Exception):
    pass


class WitnessClient:
    def __init__(self, base_url, write_token="", read_token="", timeout=3.0):
        self.base, self.wt, self.rt, self.timeout = base_url.rstrip("/"), write_token, read_token, timeout

    def _call(self, method, path, body=None, token=None, ok=(200, 201)):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json", "X-Witness-Token": token or self.rt or self.wt})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            try: payload = json.loads(e.read() or b"null")
            except ValueError: payload = None
            return e.code, payload
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            raise WitnessUnavailable(str(e)) from e

    def health(self):
        try: return self._call("GET", "/health")[0] == 200
        except WitnessUnavailable: return False

    def anchor(self, batch):
        code, obj = self._call("POST", "/anchor", {k: batch[k] for k in ("bucket", "batchHash", "root", "count", "prevBatchHash")}, token=self.wt)
        if code not in (200, 201):
            raise WitnessUnavailable(f"anchor refused ({code}): {obj}")
        return obj

    def get(self, bucket):
        code, obj = self._call("GET", "/anchor/" + bucket)
        return obj if code == 200 else None

    def list(self):
        return self._call("GET", "/anchors")[1] or []

    def check_receipt(self, receipt):
        return bool((self._call("POST", "/check", receipt)[1] or {}).get("valid"))
