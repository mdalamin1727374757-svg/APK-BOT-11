"""Per-project: dependency report, AI suggestions, own signing key, package name."""
import re
from aiogram import Router
from aiogram.filters import Command, CommandObject
from aiogram.types import Message
import ai, apkbuild, apphandlers, config, core
from db import q

pt = Router()
PACKAGE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")
JAVA_WORDS = {"abstract", "boolean", "break", "byte", "case", "catch", "char", "class", "const", "continue",
              "default", "do", "double", "else", "enum", "extends", "final", "float", "for", "goto", "if",
              "import", "int", "interface", "long", "native", "new", "package", "private", "public", "return",
              "short", "static", "super", "switch", "this", "throw", "try", "void", "while"}

def valid_package(name):
    return len(name) <= 100 and bool(PACKAGE.match(name)) and not JAVA_WORDS & set(name.split("."))

def pref(key):
    row = q("SELECT value FROM prefs WHERE key=?", key)
    return row[0][0] if row else ""

def source_files(uid, pid_text):
    """(pid, {path: text}) of the newest version of the user's project, or None."""
    project = apphandlers.own_project(uid, pid_text) if pid_text.isdigit() else None
    if not project:
        return None
    path = config.DATA_DIR / "projects" / str(int(pid_text)) / f"v{project[2]}.zip"
    if not path.exists():
        return None
    files = apkbuild.read_zip(path.read_bytes())
    return int(pid_text), {n: b.decode("utf-8", "ignore") for n, b in files.items()
                           if n.endswith((".html", ".js", ".css", ".gradle", ".kts")) and n != "check_js.py"}

def dependencies(files):
    found = set()
    for name, text in files.items():
        if name.endswith((".html", ".css", ".js")):
            found |= set(re.findall(r"""(?:src=|href=|url\(|@import\s+|fetch\(\s*)["']?(https?://[^"'\s)<>]+)""", text))
        elif name.endswith((".gradle", ".kts")):
            found |= set(re.findall(r"""(?:implementation|api)\s*\(?\s*["']([^"']+)["']""", text))
    return sorted(found)

@pt.message(Command("deps"))
async def deps(m: Message, command: CommandObject):
    data = source_files(m.from_user.id, (command.args or "").strip())
    if not data:
        return await m.answer("/deps অ্যাপID")
    found = dependencies(data[1])
    await m.answer(("বাইরের নির্ভরতা:\n" + "\n".join(found))[:4000] if found else "বাইরের কোনো নির্ভরতা পাওয়া যায়নি।")

@pt.message(Command("suggest"))
async def suggest(m: Message, command: CommandObject):
    uid = m.from_user.id
    data = source_files(uid, (command.args or "").strip())
    if not data:
        return await m.answer("/suggest অ্যাপID")
    code = "\n".join(f"=== {n}\n{t}" for n, t in data[1].items())[:12000]
    if not core.within_quota(uid, len(code) // 3 + 1500):
        return await m.answer("আজকের quota যথেষ্ট নয়।")
    try:
        text, used = await ai.ask("Suggest 5 concrete improvements for this app. Short, in Bangla.", code, 1500)
        core.add_usage(uid, used)
        await m.answer(f"{text[:3800]}\n\nকরতে চাইলে: /edit {data[0]} আপনার পছন্দের পরিবর্তন")
    except Exception as e:
        await m.answer(f"ব্যর্থ: {e}")

@pt.message(Command("package"))
async def package(m: Message, command: CommandObject):
    a = (command.args or "").split()
    if len(a) != 2 or not a[0].isdigit() or not apphandlers.own_project(m.from_user.id, a[0]) or not valid_package(a[1]):
        return await m.answer("/package অ্যাপID com.yourname.app (ছোট হাতের ইংরেজি)")
    q("INSERT OR REPLACE INTO prefs VALUES(?,?)", f"pkg:{int(a[0])}", a[1])
    await m.answer("সেভ হয়েছে। নতুন APK নিন; ফোনে এটি আলাদা অ্যাপ হিসেবে ইনস্টল হবে।")

@pt.message(Command("signing"))
async def signing(m: Message, command: CommandObject):
    a = (command.args or "").split()
    if len(a) != 2 or not a[0].isdigit() or a[1] not in ("own", "shared") or not apphandlers.own_project(m.from_user.id, a[0]):
        return await m.answer("/signing অ্যাপID own|shared")
    q("INSERT OR REPLACE INTO prefs VALUES(?,?)", f"sign:{int(a[0])}", a[1])
    await m.answer("সেভ হয়েছে। আগে ইনস্টল করা থাকলে সেটি uninstall করে নতুনটি ইনস্টল করতে হবে।")
