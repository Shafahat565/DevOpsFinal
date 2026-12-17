import re
from cvf.web.app import create_app
from cvf.finops import datagen
from cvf.integrity import sealer

P = "demo-co"


def make_client(store, witness, role="analyst"):
    app = create_app(store=store, witness=witness, sources_factory=lambda: [])
    c = app.test_client()
    r = c.post("/login", data={"username": role, "password": role + "123"}, follow_redirects=False)
    assert r.status_code == 302
    with c.session_transaction() as s: token = s["csrf"]
    return c, token


def act(c, token, name, **kw):
    return c.post(f"/action/{name}", data={"csrf": token, **kw}, follow_redirects=True)


def test_login_required_and_wrong_password(store, witness):
    app = create_app(store=store, witness=witness, sources_factory=lambda: [])
    c = app.test_client()
    assert c.get("/").status_code == 302 and "/login" in c.get("/").headers["Location"]
    r = c.post("/login", data={"username": "analyst", "password": "bad"})
    assert b"Wrong username or password" in r.data


def test_full_story_through_the_web(store, witness, fclock):
    c, t = make_client(store, witness, "admin")
    assert b"No scan yet" in c.get("/").data
    assert b"Demo data loaded" in act(c, t, "load").data
    r = act(c, t, "scan"); assert b"score 19" in r.data
    for page in ("/", "/findings", "/findings?stage=Optimize", "/costs", "/integrity", "/alerts", f"/history?record={P}/FO-04/vm-dev-02"):
        assert c.get(page).status_code == 200, page
    assert b"vm-dev-02" in c.get("/findings").data and b"UNTAGGED" in c.get("/costs").data
    fclock.advance(minutes=2)
    assert b"Sealed 1 minute" in act(c, t, "seal").data
    assert b"ALL OK" in act(c, t, "verify").data
    # attack, then the page must show it
    store.events.update_one({"recordId": f"{P}/FO-04/vm-dev-02", "seq": 1}, {"$set": {"payload.monthlySaving": 1.0}})
    page = act(c, t, "verify").data
    assert b"PROBLEMS FOUND" in page and b"MODIFIED" in page and b"TAMPER DETECTED" in page
    assert b"INTEGRITY" not in page and b"TAMPERING OR DAMAGE" in c.get("/").data
    r = c.get(f"/prove?record={P}/FO-02/account-budget&seq=1", follow_redirects=True)
    assert r.status_code == 200
    assert c.get("/api/summary").get_json()["lastScan"]["score"] == 19
    assert len(c.get("/api/findings").get_json()) == 14


def test_roles_and_csrf(store, witness):
    c, t = make_client(store, witness, "reviewer")
    assert c.post("/action/load", data={"csrf": t}).status_code == 403          # reviewer cannot load data
    assert c.post("/action/recover", data={"csrf": t}).status_code == 403
    assert c.post("/action/verify", data={"csrf": "wrong"}).status_code == 400   # bad CSRF token
    assert c.post("/action/verify", data={"csrf": t}).status_code == 302          # reviewer may verify
    c2, t2 = make_client(store, witness, "analyst")
    assert c2.post("/action/backup", data={"csrf": t2}).status_code == 403        # only admin


def test_recovery_button(store, witness, fclock, tmp_path):
    from cvf.integrity import backup, recovery
    c, t = make_client(store, witness, "admin")
    act(c, t, "load"); act(c, t, "scan"); fclock.advance(minutes=2); act(c, t, "seal")
    folder, _ = backup.make_backup(store, str(tmp_path))
    store.events.delete_many({})
    c.application.config["CV"]  # app created with sources_factory returning []; build a fresh app with a real source
    app = create_app(store=store, witness=witness, sources_factory=lambda: [recovery.BackupFileSource(folder)])
    c2 = app.test_client(); c2.post("/login", data={"username": "admin", "password": "admin123"})
    with c2.session_transaction() as s: t2 = s["csrf"]
    out = c2.post("/action/recover", data={"csrf": t2}, follow_redirects=True).data
    assert b"Recovery:" in out and b"Verification after: OK" in out


def test_health_and_prometheus_metrics(store, witness):
    app = create_app(store=store, witness=witness, sources_factory=lambda: [])
    c = app.test_client()
    r_health = c.get("/health")
    assert r_health.status_code == 200
    body = r_health.get_json()
    assert body["status"] == "ok" and body["service"] == "chainvault-web"

    r_metrics = c.get("/metrics")
    assert r_metrics.status_code == 200
    assert "text/plain" in r_metrics.content_type
    text = r_metrics.data.decode("utf-8")
    assert "chainvault_up 1" in text
    assert "chainvault_http_requests_total" in text
    assert "chainvault_open_findings_total" in text
