"""Website -> app, voice -> app, history, search, share."""
import json, logging
import aiohttp
from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
import apphandlers, config, core, flow, vault
from db import q

mo = Router()
SPEECH = {"Groq": ("https://api.groq.com/openai/v1/audio/transcriptions", "whisper-large-v3-turbo"),
          "OpenAI": ("https://api.openai.com/v1/audio/transcriptions", "whisper-1")}

def site_app(url):
    target = json.dumps(url).replace("<", "\\u003c")
    return {"index.html": f'<!doctype html><meta charset="utf-8"><script>location.replace({target})</script>'.encode()}

@mo.message(StateFilter(None), F.chat.type == "private", F.text.regexp(r"^https://[^\s\"'<>]+$"))
async def website(m: Message, state: FSMContext):
    await flow.ask_name(m, state, assets=site_app(m.text))

async def transcribe(audio):
    for name, _, env_key, _, _ in config.PROVIDERS:
        key = vault.get(name) or env_key
        if name not in SPEECH or not key:
            continue
        url, model = SPEECH[name]
        form = aiohttp.FormData()
        form.add_field("model", model)
        form.add_field("file", audio, filename="voice.ogg")
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=120)) as s:
                async with s.post(url, data=form, headers={"Authorization": f"Bearer {key}"}) as r:
                    if r.status == 200:
                        return (await r.json())["text"]
                    logging.warning("%s speech HTTP %s", name, r.status)
        except Exception:
            logging.exception("%s speech failed", name)
    return None

@mo.message(F.voice, F.chat.type == "private")
async def voice(m: Message, state: FSMContext, bot: Bot):
    uid = m.from_user.id
    if not core.allowed(uid, m.chat.id, "general_builder") or not core.within_quota(uid, 1000):
        return await m.answer("অনুমতি বা quota নেই।")
    if m.voice.duration > 180:
        return await m.answer("৩ মিনিটের মধ্যে voice দিন।")
    text = await transcribe((await bot.download(m.voice)).read())
    if not text:
        return await m.answer("Voice বুঝতে পারিনি। Voice-এর জন্য Groq বা OpenAI key লাগে।")
    core.add_usage(uid, 1000)
    await m.answer(f"শুনলাম: {text[:1000]}")
    await flow.ask_name(m, state, request=text)

@mo.message(Command("history"))
async def history(m: Message):
    rows = q("SELECT time,old,new FROM audit WHERE actor=? AND action='build' ORDER BY n DESC LIMIT 15", m.from_user.id)
    await m.answer("\n".join(f"{t[:16]} অ্যাপ #{p} ({h})" for t, p, h in rows) or "কোনো build নেই")

@mo.message(Command("search"))
async def search(m: Message, command: CommandObject):
    rows = q("SELECT id,name FROM projects WHERE owner=? AND instr(lower(name), lower(?))>0 LIMIT 20",
             m.from_user.id, command.args or "")
    await m.answer("\n".join(f"#{i} {n}" for i, n in rows) or "পাওয়া যায়নি")

@mo.message(Command("share"))
async def share(m: Message, command: CommandObject):
    a = (command.args or "").split()
    project = apphandlers.own_project(m.from_user.id, a[0]) if len(a) == 2 else None
    if not project or not a[1].isdigit() or not q("SELECT 1 FROM users WHERE id=?", int(a[1])):
        return await m.answer("/share অ্যাপID user-ID (user-কে আগে বট চালু করতে হবে)")
    source = config.DATA_DIR / "projects" / str(int(a[0])) / f"v{project[2]}.zip"
    if not source.exists():
        return await m.answer("ফাইলটি আর নেই।")
    apphandlers.save(int(a[1]), project[1], source.read_bytes())
    await m.answer("শেয়ার হয়েছে।")
