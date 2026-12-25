"""Look editor, version name, AI docs/optimize/translate, checks, payments, monitoring."""
import json, os, re, shutil
from datetime import timedelta
from aiogram import Router
from aiogram.filters import Command, CommandObject
from aiogram.types import BufferedInputFile, Message
from aiogram import F
import ai, apphandlers, appwriter, config, core, limits
import project_tools as tools
from db import q

st = Router()
owner = F.from_user.id == config.OWNER_ID
FONTS = {"sans": "sans-serif", "serif": "serif", "mono": "monospace"}

def look(pid):
    return json.loads(tools.pref(f"look:{pid}") or "{}")

def styled(assets, pid, name):
    """Apply the saved look at build time; the stored source stays untouched."""
    cfg, extra = look(pid), ""
    if cfg.get("theme") == "dark":
        extra += "<style>html{filter:invert(1) hue-rotate(180deg);background:#fff}img,video,canvas{filter:invert(1) hue-rotate(180deg)}</style>"
    if "color" in cfg:
        extra += f"<style>button,input[type=submit]{{background:{cfg['color']}!important;color:#fff!important}}:root{{accent-color:{cfg['color']}}}</style>"
    if "font" in cfg:
        extra += f"<style>body,body *{{font-family:{FONTS[cfg['font']]}!important}}</style>"
    if cfg.get("splash") == "on":
        title = "".join(ch for ch in name if ch not in "<>&\"'")
        extra += ('<div id="_sp" style="position:fixed;inset:0;z-index:99999;display:flex;align-items:center;'
                  f'justify-content:center;background:{cfg.get("color", "#222")};color:#fff;font-size:28px">{title}</div>'
                  '<script>setTimeout(function(){document.getElementById("_sp").remove()},1500)</script>')
    if not extra:
        return assets
    return {**assets, "index.html": assets["index.html"] + extra.encode()}

def mine(m, pid):
    return pid.isdigit() and apphandlers.own_project(m.from_user.id, pid)

@st.message(Command("theme", "color", "font", "splash"))
async def edit_look(m: Message, command: CommandObject):
    a, key = (command.args or "").split(), command.command
    valid = {"theme": lambda v: v in ("light", "dark"), "color": lambda v: bool(re.fullmatch(r"#[0-9a-fA-F]{6}", v)),
             "font": lambda v: v in FONTS, "splash": lambda v: v in ("on", "off")}
    if len(a) != 2 or not mine(m, a[0]) or not valid[key](a[1]):
        return await m.answer("/theme ID light|dark\n/color ID #2a9d5c\n/font ID sans|serif|mono\n/splash ID on|off")
    q("INSERT OR REPLACE INTO prefs VALUES(?,?)", f"look:{int(a[0])}", json.dumps({**look(int(a[0])), key: a[1]}))
    await m.answer("সেভ হয়েছে। 'আমার অ্যাপ' থেকে নতুন APK নিন।")

@st.message(Command("version"))
async def version(m: Message, command: CommandObject):
    a = (command.args or "").split()
    if len(a) != 2 or not mine(m, a[0]) or not re.fullmatch(r"\d{1,3}(\.\d{1,3}){1,3}", a[1]):
        return await m.answer("/version ID 1.2.0")
    q("INSERT OR REPLACE INTO prefs VALUES(?,?)", f"ver:{int(a[0])}", a[1])
    await m.answer("সেভ হয়েছে।")

TASKS = {"docs": "Write short user documentation in Bangla for this app.",
         "optimize": "List concrete performance optimizations for this code, in Bangla.",
         "refactor": "Explain how to refactor this code for readability, in Bangla.",
         "changelog": "Write release notes in Bangla from this diff between the previous and current version."}

@st.message(Command(*TASKS))
async def ai_task(m: Message, command: CommandObject):
    uid, arg = m.from_user.id, (command.args or "").strip()
    data = tools.source_files(uid, arg)
    if not data:
        return await m.answer(f"/{command.command} অ্যাপID")
    text = "\n".join(f"=== {n}\n{t}" for n, t in data[1].items())
    if command.command == "changelog":
        import apkbuild, difflib
        pid, ver = data[0], apphandlers.own_project(uid, arg)[2]
        old_path = config.DATA_DIR / "projects" / str(pid) / f"v{ver - 1}.zip"
        if not old_path.exists():
            return await m.answer("আগের version নেই।")
        old = apkbuild.read_zip(old_path.read_bytes())
        text = "\n".join(line for n, t in data[1].items() for line in difflib.unified_diff(
            old.get(n, b"").decode("utf-8", "ignore").splitlines(), t.splitlines(), n, n, lineterm=""))
    text = text[:12000]
    if not core.within_quota(uid, len(text) // 3 + 2000):
        return await m.answer("আজকের quota যথেষ্ট নয়।")
    try:
        answer, used = await ai.ask(TASKS[command.command], text or "no changes", 2000)
        core.add_usage(uid, used)
        await m.answer_document(BufferedInputFile(answer.encode(), f"{command.command}.md"))
    except Exception as e:
        await m.answer(f"ব্যর্থ: {e}")

@st.message(Command("translate"))
async def translate(m: Message, command: CommandObject):
    uid, a = m.from_user.id, (command.args or "").split(maxsplit=1)
    data = tools.source_files(uid, a[0]) if len(a) == 2 else None
    if not data:
        return await m.answer("/translate ID English")
    old = {n.removeprefix("app/src/main/assets/"): t.encode() for n, t in data[1].items() if n.startswith("app/src/main/assets/")}
    if "index.html" not in old:
        return await m.answer("এই project অনুবাদ করা যাবে না।")
    try:
        assets = await appwriter.write_app(f"Translate all visible text to {a[1][:30]}. Change nothing else.",
                                           max(core.user(uid)["tokens"], 6000), limits.get("max_files"), m.answer,
                                           lambda n: core.add_usage(uid, n), lambda n: core.within_quota(uid, n), existing=old)
        await apphandlers.offer(m, uid, apphandlers.own_project(uid, a[0])[1], assets=assets, pid=data[0])
        await m.answer("অনুবাদ হয়েছে। 'আমার অ্যাপ' থেকে APK নিন।")
    except Exception as e:
        await m.answer(f"ব্যর্থ: {e}")

def check(files):
    """Static release/accessibility check of a web app."""
    page = "".join(t for n, t in files.items() if n.endswith(".html"))
    out = []
    if not re.search(r"<meta[^>]+viewport", page, re.I):
        out.append("viewport meta নেই")
    if re.search(r"<img(?![^>]*\balt=)[^>]*>", page, re.I):
        out.append("কিছু ছবিতে alt লেখা নেই")
    if not re.search(r"<html[^>]+lang=", page, re.I):
        out.append("html lang নেই")
    if re.search(r"""(src|href)=["']http://""", page, re.I):
        out.append("অনিরাপদ http:// লিংক আছে")
    if tools.dependencies(files):
        out.append("ইন্টারনেট থেকে ফাইল লোড করে; offline-এ সমস্যা হতে পারে")
    return out

@st.message(Command("check"))
async def check_app(m: Message, command: CommandObject):
    data = tools.source_files(m.from_user.id, (command.args or "").strip())
    if not data:
        return await m.answer("/check অ্যাপID")
    await m.answer("\n".join(check(data[1])) or "সাধারণ পরীক্ষায় সমস্যা পাওয়া যায়নি।")

@st.message(Command("timeline"))
async def timeline(m: Message):
    rows = q("SELECT time,action FROM audit WHERE actor=? ORDER BY n DESC LIMIT 20", m.from_user.id)
    await m.answer("\n".join(f"{t[:16]} {a}" for t, a in rows) or "কিছু নেই")

@st.message(Command("paid"), owner)
async def paid(m: Message, command: CommandObject):
    if len((command.args or "").split()) < 3:
        return await m.answer("/paid userID টাকা TrxID")
    core.audit(m.from_user.id, "payment", "", command.args[:200])
    await m.answer("রেকর্ড হয়েছে। Plan দিতে /setplan ব্যবহার করুন।")

@st.message(Command("payments", "subscriptions"), owner)
async def records(m: Message, command: CommandObject):
    action = "payment" if command.command == "payments" else "setplan"
    rows = q("SELECT time,old,new FROM audit WHERE action=? ORDER BY n DESC LIMIT 20", action)
    await m.answer("\n".join(f"{t[:10]} {o} {n}" for t, o, n in rows) or "কিছু নেই")

def active(days):
    since = str(core.now().date() - timedelta(days=days - 1))
    return q("SELECT COUNT(DISTINCT user) FROM usage WHERE day>=?", since)[0][0]

@st.message(Command("system"), owner)
async def system(m: Message):
    disk = shutil.disk_usage(config.DATA_DIR)
    try:
        mem = dict(line.split(":") for line in open("/proc/meminfo"))
        ram = f"{int(mem['MemAvailable'].split()[0]) // 1024} MB খালি (host)"
    except (OSError, KeyError):
        ram = "জানা যায়নি"
    await m.answer(f"CPU load: {os.getloadavg()[0]:.2f}\nRAM: {ram}\nDisk খালি: {disk.free // 1_000_000} MB\n"
                   f"Active user (আজ/৭/৩০ দিন): {active(1)}/{active(7)}/{active(30)}")

@st.message(Command("retention"), owner)
async def retention(m: Message, command: CommandObject):
    if not (command.args or "").isdigit() or int(command.args) < 35:
        return await m.answer("/retention দিন (কমপক্ষে 35): পুরোনো token হিসাব মোছে")
    q("DELETE FROM usage WHERE day<?", str(core.now().date() - timedelta(days=int(command.args))))
    await m.answer("সম্পন্ন")
