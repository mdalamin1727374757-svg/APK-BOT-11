import shutil, subprocess, tempfile
import pytest
import test_core  # sets the environment
import localapk

def test_local_apk_is_valid():
    apk = localapk.build({"index.html": b"<h1>Hi</h1>" * 200000}, "আমার অ্যাপ", 12)
    assert localapk.signing_identity()[1] == localapk.signing_identity()[1]
    if not shutil.which("apksigner"):
        pytest.skip("Android tools not installed")
    f = tempfile.NamedTemporaryFile(suffix=".apk", delete=False)
    f.write(apk)
    f.close()
    check = subprocess.run(["apksigner", "verify", "-v", f.name], capture_output=True, text=True)
    assert check.returncode == 0, check.stdout + check.stderr
    info = subprocess.run(["aapt", "dump", "xmltree", f.name, "AndroidManifest.xml"], capture_output=True, text=True).stdout
    assert "com.appbuilder.p12" in info and "আমার অ্যাপ" in info and "MainActivity" in info, info

def test_busy_is_retried(monkeypatch):
    import asyncio, ai
    calls = []
    async def fake(*a):
        calls.append(1)
        if len(calls) < 3:
            raise ai.Busy("HTTP 429", 0)
        return "ok", 1
    monkeypatch.setattr(ai, "_call", fake)
    assert asyncio.run(ai._retry()) == ("ok", 1)

def test_logo_and_alignment():
    import io, zipfile, struct, flow, apktemplate
    from PIL import Image
    src = io.BytesIO()
    Image.new("RGB", (640, 480), "red").save(src, "JPEG")
    icon = flow.to_icon(src.getvalue())
    apk = localapk.build({"index.html": b"x", "app-icon.png": icon}, "Logo", 3)
    z = zipfile.ZipFile(io.BytesIO(apk))
    info = z.getinfo("resources.arsc")
    n, e = struct.unpack_from("<HH", apk, info.header_offset + 26)
    assert info.compress_type == 0 and (info.header_offset + 30 + n + e) % 4 == 0
    assert z.read(apktemplate.ICON_PATH) == icon
    if shutil.which("apksigner"):
        f = tempfile.NamedTemporaryFile(suffix=".apk", delete=False)
        f.write(apk)
        f.close()
        assert subprocess.run(["apksigner", "verify", f.name]).returncode == 0
        out = subprocess.run(["aapt", "dump", "badging", f.name], capture_output=True, text=True).stdout
        assert f"icon='{apktemplate.ICON_PATH}'" in out, out

def test_package_and_own_key():
    import project_tools as t
    assert t.valid_package("com.me.app") and not t.valid_package("com.new.app") and not t.valid_package("App")
    assert t.dependencies({"a.html": '<script src="https://x.com/a.js"></script>'}) == ["https://x.com/a.js"]
    assert localapk.signing_identity("p1")[1] != localapk.signing_identity()[1]
    apk = localapk.build({"index.html": b"x"}, "A", 1, "com.me.app", True)
    if shutil.which("apksigner"):
        f = tempfile.NamedTemporaryFile(suffix=".apk", delete=False)
        f.write(apk)
        f.close()
        assert subprocess.run(["apksigner", "verify", f.name]).returncode == 0
        out = subprocess.run(["aapt", "dump", "badging", f.name], capture_output=True, text=True).stdout
        assert "name='com.me.app'" in out, out

def test_look_version_and_check():
    import studio
    from db import q
    q("INSERT OR REPLACE INTO prefs VALUES('look:44','{\"theme\":\"dark\",\"splash\":\"on\"}')")
    out = studio.styled({"index.html": b"<html></html>"}, 44, "A<b>")
    assert b"invert(1)" in out["index.html"] and b"<b>" not in out["index.html"]
    assert studio.check({"index.html": "<img src=a.png>"})
    apk = localapk.build(out, "A", 44, version="2.5.0")
    if shutil.which("aapt"):
        f = tempfile.NamedTemporaryFile(suffix=".apk", delete=False)
        f.write(apk)
        f.close()
        info = subprocess.run(["aapt", "dump", "badging", f.name], capture_output=True, text=True).stdout
        assert "versionName='2.5.0'" in info, info
