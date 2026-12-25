import base64, os, tempfile
d = tempfile.mkdtemp()
os.environ.update(DATA_DIR=d, BACKUP_DIR=d + "/bk", OWNER_ID="1",
                  MASTER_KEY=base64.b64encode(b"k" * 32).decode())
import backup, core
from db import q

def test_permissions_and_restore():
    q("INSERT OR REPLACE INTO perms VALUES('user',2,'chat',1)")
    q("INSERT OR REPLACE INTO perms VALUES('kill',0,'chat',0)")
    assert core.allowed(1, 0, "chat") and not core.allowed(2, 0, "chat")
    name = backup.create()
    q("DELETE FROM perms")
    backup.restore(name, apply=True)
    assert not core.allowed(2, 0, "chat")

def test_provider_fallback(monkeypatch):
    import asyncio, ai, config
    monkeypatch.setattr(config, "PROVIDERS", [("A", "u1", "k", "m", "f"), ("B", "u2", "", "m", "f"),
                                              ("C", "u3", "k", "m", "f")])
    async def fake(url, *args):
        if url == "u1":
            raise RuntimeError("HTTP 429")
        return url, 1
    monkeypatch.setattr(ai, "_call", fake)
    assert asyncio.run(ai.ask("s", "p", 10)) == ("u3", 1)

def test_vault():
    import vault
    vault.put("Gemini", "secret-value-1234567890")
    assert vault.get("Gemini") == "secret-value-1234567890"
    assert b"secret-value" not in q("SELECT blob FROM secrets")[0][0]
    vault.delete("Gemini")
    assert vault.get("Gemini") is None

def test_apk_project_and_queue(monkeypatch):
    import apkbuild, asyncio, apphandlers, main
    src = apkbuild.android_project({"index.html": b"<html></html>"}, 'x"<y', 7, 2)
    files = apkbuild.read_zip(src)
    assert apkbuild.find_project(files)[0] == "gradle"
    assert 'label="xy"' in files["app/src/main/AndroidManifest.xml"].decode()
    assert apkbuild.find_project({"a/index.html": b"", "a/s.js": b""}) == ("web", {"index.html": b"", "s.js": b""})
    pid, ver = apphandlers.save(1, "x", src)
    assert ver == 1 and apphandlers.own_project(1, pid) and not apphandlers.own_project(2, pid)
    import yaml
    assert yaml.safe_load(apkbuild.WORKFLOW)["jobs"]["apk"]["steps"][-1]["with"]["name"] == "apk"

def test_user_gate_and_multifile(monkeypatch):
    import asyncio, limits, appwriter
    q("DELETE FROM users")
    q("INSERT OR REPLACE INTO settings VALUES('max_users',1)")
    q("INSERT OR REPLACE INTO settings VALUES('daily_default',123)")
    assert limits.admit(50) and limits.admit(50) and not limits.admit(51) and limits.admit(1)
    assert core.user(50)["daily"] == 123
    replies = ['{"files":[{"path":"index.html"},{"path":"app.js"}]}',
               '<html><script src="app.js"></script>', '</html><<END>>', 'var a=1;<<END>>']
    async def fake(*a):
        return ("OK" if "reviewer" in a[0] else replies.pop(0)), 1
    async def progress(t):
        pass
    monkeypatch.setattr(appwriter, "ask", fake)
    out = asyncio.run(appwriter.write_app("x", 100, 5, progress, lambda n: None, lambda n: True))
    assert out["index.html"].endswith(b"</html>") and b"<script>var a=1;</script>" in appwriter.preview(out)
