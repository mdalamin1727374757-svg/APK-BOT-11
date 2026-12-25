"""Feeds fake Telegram updates through the real dispatcher. AI and GitHub are faked."""
import asyncio, io, time, zipfile
import test_core  # sets the environment
from aiogram import Bot, Dispatcher
from aiogram.client.session.base import BaseSession
from aiogram.types import Chat, Message, Update
import agents, apkbuild, apphandlers, appwriter, extras, flow, handlers, limits, pro

sent = []
class Fake(BaseSession):
    async def make_request(self, bot, method, timeout=None):
        sent.append(method)
        if type(method).__name__.startswith(("Send", "Edit")):
            return Message(message_id=len(sent), date=0, chat=Chat(id=1, type="private")).as_(bot)
        return True
    async def close(self): pass
    async def stream_content(self, *a, **k):
        yield b""

async def fake_ask(system, prompt, n):
    if "architect" in system:
        return '{"files":[{"path":"index.html"}]}', 1
    if "reviewer" in system:
        return "OK", 1
    return "<html><body>Calculator</body></html><<END>>", 1
async def fake_build(source):
    return b"APK", None

def test_idea_to_apk():
    agents.ask = appwriter.ask = fake_ask
    apkbuild.build = fake_build
    dp = Dispatcher()
    import control
    dp.include_router(control.c)
    import menu
    dp.include_router(menu.mn)
    import member
    dp.include_router(member.mb)
    import more
    dp.include_router(more.mo)
    import project_tools
    dp.include_router(project_tools.pt)
    import studio
    dp.include_router(studio.st)
    dp.include_router(flow.f)
    dp.include_router(pro.p)
    dp.include_router(extras.x)
    dp.include_router(apphandlers.router)
    dp.include_router(handlers.r)
    dp.message.outer_middleware(limits.Gate())
    dp.callback_query.outer_middleware(limits.Gate())
    bot = Bot("1:a", session=Fake())
    user = {"id": 1, "is_bot": False, "first_name": "o"}
    chat = {"id": 1, "type": "private"}
    def msg(text, i):
        return {"message_id": i, "date": int(time.time()), "chat": chat, "from": user, "text": text}
    async def run():
        steps = [("m", "/start"), ("c", "owner"), ("c", "limits"), ("c", "lim:max_users"), ("m", "5"),
                 ("c", "keys"), ("c", "kset:Gemini"), ("m", "k" * 30), ("m", "/users"), ("m", "/providers"), ("c", "pu:Groq"), ("c", "pt:OpenAI"), ("c", "pt:OpenAI"),
                 ("c", "build:general"), ("m", "calculator app"), ("m", "Calc"), ("c", "nologo"), ("m", "/projects"), ("c", "new"), ("c", "help"), ("c", "apps"), ("c", "app:1"), ("c", "get:1"),
                 ("c", "dup:1"), ("c", "ver:1"), ("m", "/setplan 5 vip 3"), ("m", "/myplan"), ("m", "/support hi"),
                 ("m", "/reply 5 ok"), ("m", "https://example.com"), ("m", "Site"), ("c", "nologo"),
                 ("m", "/history"), ("m", "/search Si"), ("m", "/share 1 1"), ("m", "/package 1 com.me.calc"), ("m", "/signing 1 own"), ("m", "/deps 1"), ("m", "/theme 1 dark"), ("m", "/color 1 #2a9d5c"), ("m", "/font 1 serif"), ("m", "/splash 1 on"),
                 ("m", "/version 1 2.1.0"), ("m", "/check 1"), ("m", "/timeline"), ("m", "/paid 5 100 abc"), ("m", "/payments"),
                 ("m", "/system"), ("m", "/retention 90"), ("m", "/tutorial"), ("c", "page:0"), ("m", "/docs 1"),
                 ("c", "get:1"), ("c", "ren:1"), ("m", "Calc2"), ("c", "o:users"), ("c", "o:backup"), ("c", "o:audit"), ("c", "o:more"),
                 ("c", "o:maint"), ("c", "o:maint"), ("c", "o:prov"), ("c", "del:1"), ("c", "delyes:1"), ("m", "/apps"), ("m", "/addbutton Help | hello"), ("m", "/start"),
                 ("m", "/stats"), ("m", "/export"), ("m", "/reset"), ("c", "xok"), ("m", "/cancel"), ("m", "/keystore"), 
                 ("m", "/lang bn"), ("c", "build:ai"), ("c", "tpl:chat")]
        for i, (kind, value) in enumerate(steps, 1):
            body = {"message": msg(value, i)} if kind == "m" else {"callback_query": {
                "id": str(i), "from": user, "chat_instance": "x", "data": value, "message": msg("menu", i)}}
            await dp.feed_update(bot, Update.model_validate({"update_id": i, **body}, context={"bot": bot}))
    asyncio.run(run())
    captions = [getattr(m, "caption", "") or "" for m in sent]
    assert any("APK তৈরি" in c for c in captions), [getattr(m, "text", None) for m in sent]
    assert not any("APK তৈরি হয়নি" in c for c in captions)
    assert "Source Code" not in captions

def test_export_reset_import():
    from db import q
    q("INSERT OR REPLACE INTO buttons VALUES('a','b',1)")
    spec = extras.parse_spec(extras.export_spec())
    extras.apply_spec(None)
    assert not q("SELECT * FROM buttons")
    extras.apply_spec(spec)
    assert q("SELECT label FROM buttons") == [("a",)]

def test_keystore_and_cost_cap():
    import base64, core, pro
    from cryptography.hazmat.primitives.serialization import pkcs12
    from db import q
    b64, pw = pro.new_keystore()
    assert pkcs12.load_key_and_certificates(base64.b64decode(b64), pw.encode())[0]
    q("INSERT OR REPLACE INTO settings VALUES('price',100)")
    q("INSERT OR REPLACE INTO settings VALUES('cost_cap',1)")
    assert not core.within_quota(999, 20000)

def test_native_zip_is_converted(monkeypatch):
    import apkbuild
    monkeypatch.setattr(apkbuild, "configured", lambda: False)
    got = {}
    async def fake_name(m, state, request=None, assets=None):
        got["request"] = request
    monkeypatch.setattr(flow, "ask_name", fake_name)
    data = apkbuild.make_zip({"settings.gradle": "", "app/Main.java": "class Main{}"})
    class Doc:
        file_name, file_size = "p.zip", len(data)
    class Msg:
        document = Doc()
        from_user = type("U", (), {"id": 1})
        chat = type("C", (), {"id": 1})
        async def answer(self, *a, **k): pass
        async def answer_document(self, *a, **k): pass
    class FakeBot:
        async def download(self, d):
            return io.BytesIO(data)
    asyncio.run(handlers.document(Msg(), FakeBot(), None))
    assert "class Main" in got["request"]

def test_open_to_all_unlimited_and_never_incomplete(monkeypatch):
    import ai, core
    from db import q
    q("DELETE FROM perms"); q("DELETE FROM settings")
    assert core.allowed(777, 777, "apk")
    core.user(777); q("UPDATE users SET daily=0 WHERE id=777")
    assert core.within_quota(777, 10**9)
    sizes = []
    async def big(*a):
        sizes.append(a[-1])
        if a[-1] > 3000:
            raise ai.TooBig("HTTP 413")
        return "ok", 1
    monkeypatch.setattr(ai, "_call", big)
    assert asyncio.run(ai._retry("s", "p", 10000)) == ("ok", 1) and sizes == [10000, 5000, 2500]
    async def endless(system, prompt, n):
        if "architect" in system:
            return '{"files":[{"path":"index.html"}]}', 1
        return ("<html>small</html>" if "SMALL" in system else "<html>part"), 1
    async def progress(t): pass
    monkeypatch.setattr(appwriter, "ask", endless)
    out = asyncio.run(appwriter.write_app("x", 100, 5, progress, lambda n: None, lambda n: True))
    assert out == {"index.html": b"<html>small</html>"}
