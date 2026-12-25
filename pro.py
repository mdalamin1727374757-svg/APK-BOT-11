"""Templates, own keys, keystore, fork/diff, bug reports, language, group AI, publish."""
import base64, difflib, secrets
from datetime import datetime, timedelta, timezone
from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.types import BufferedInputFile, CallbackQuery, Message
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID
import ai, apkbuild, apphandlers, config, core, flow, limits, vault
from db import q
from keyboards import kb

p = Router()
owner = F.from_user.id == config.OWNER_ID
TEMPLATES = {
    "chat": ("Chatbot", "A chatbot app. The user enters their own AI API key in settings; keep chat history."),
    "sum": ("Document Summarizer", "An app that summarizes pasted or uploaded text using the user's own AI API key."),
    "tool": ("Image/Text Tool", "An app that explains a chosen image or rewrites text using the user's own AI API key."),
}

@p.callback_query(F.data == "build:ai")
async def templates(c: CallbackQuery, state: FSMContext):
    if not core.allowed(c.from_user.id, c.message.chat.id, "ai_builder"):
        return await c.answer("অনুমতি নেই", show_alert=True)
    await state.update_data(feature="ai_builder")
    await state.set_state("describe")
    rows = [[(label, f"tpl:{key}")] for key, (label, _) in TEMPLATES.items()]
    await c.message.answer("Template বাছুন, অথবা নিজের আইডিয়া লিখুন।", reply_markup=kb(*rows))
    await c.answer()

@p.callback_query(F.data.startswith("tpl:"))
async def template(c: CallbackQuery, state: FSMContext):
    await c.answer()
    await flow.ask_name(c.message, state, request=TEMPLATES[c.data[4:]][1])

@p.message(Command("mykey"), F.chat.type == "private")
async def mykey(m: Message, command: CommandObject):
    args = (command.args or "").split()
    names = {x[0].lower(): x[0] for x in config.PROVIDERS}
    if args:
        try:
            await m.delete()
        except Exception:
            pass
    if len(args) != 2 or args[0].lower() not in names:
        return await m.answer("/mykey gemini|groq|openai KEY\nমুছতে: /mykey gemini off")
    name = f"u{m.from_user.id}:{names[args[0].lower()]}"
    vault.delete(name) if args[1] == "off" else vault.put(name, args[1])
    await m.answer("সম্পন্ন")

@p.message(Command("lang"))
async def lang(m: Message, command: CommandObject):
    value = {"bn": "Bangla", "en": "English", "auto": ""}.get((command.args or "").strip())
    if value is None:
        return await m.answer("/lang bn|en|auto  (AI-এর উত্তরের ভাষা)")
    q("INSERT OR REPLACE INTO prefs VALUES(?,?)", f"lang:{m.from_user.id}", value)
    await m.answer("সম্পন্ন")

def pref(key):
    row = q("SELECT value FROM prefs WHERE key=?", key)
    return row[0][0] if row else ""

@p.message(Command("chatai"), owner, F.chat.type != "private")
async def chatai(m: Message, command: CommandObject):
    q("INSERT OR REPLACE INTO prefs VALUES(?,?)", f"chat:{m.chat.id}", (command.args or "")[:1000])
    await m.answer("এই গ্রুপের AI নির্দেশনা সেভ হয়েছে")

@p.message(Command("ask"))
async def ask_group(m: Message, command: CommandObject):
    uid = m.from_user.id
    limit = core.user(uid)["tokens"]
    if not command.args or not core.allowed(uid, m.chat.id, "chat") or not core.within_quota(uid, limit):
        return await m.answer("/ask প্রশ্ন (অনুমতি ও quota লাগবে)")
    try:
        text, used = await ai.ask("Helpful assistant. " + pref(f"chat:{m.chat.id}"), command.args, limit)
        core.add_usage(uid, used)
        await m.answer(text[:4000])
    except Exception as e:
        await m.answer(f"ব্যর্থ: {e}")

@p.message(Command("publish"), owner)
async def publish(m: Message, command: CommandObject, bot: Bot):
    if not (m.reply_to_message and m.reply_to_message.document and command.args):
        return await m.answer("APK মেসেজে reply করে: /publish @channel বা chat ID")
    try:
        await bot.send_document(command.args.strip(), m.reply_to_message.document.file_id, caption="নতুন release")
        core.audit(m.from_user.id, "publish", "", command.args)
        await m.answer("Publish হয়েছে")
    except Exception as e:
        await m.answer(f"ব্যর্থ: {e}")

def new_keystore():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "App Builder")])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now)
            .not_valid_after(now + timedelta(days=10000)).sign(key, hashes.SHA256()))
    password = secrets.token_urlsafe(18)
    data = pkcs12.serialize_key_and_certificates(b"app", key, cert, None,
                                                 serialization.BestAvailableEncryption(password.encode()))
    return base64.b64encode(data).decode(), password

@p.message(Command("keystore"), owner, F.chat.type == "private")
async def keystore(m: Message):
    if not vault.get("keystore"):
        b64, password = new_keystore()
        vault.put("keystore", b64)
        vault.put("keystore_pass", password)
    text = f"KEYSTORE_B64={vault.get('keystore')}\nKEYSTORE_PASSWORD={vault.get('keystore_pass')}\n"
    await m.answer_document(BufferedInputFile(text.encode(), "keystore-secrets.txt"),
                            caption="Build repo > Settings > Secrets and variables > Actions-এ দুটি secret যোগ করুন। "
                                    "নিরাপদে রাখুন, তারপর এই মেসেজ মুছুন।")

@p.message(Command("fork", "diff"))
async def fork_diff(m: Message, command: CommandObject):
    uid, a = m.from_user.id, (command.args or "").split()
    project = apphandlers.own_project(uid, a[0]) if a else None
    if not project:
        return await m.answer("/fork ID\n/diff ID পুরোনো-version নতুন-version")
    folder = config.DATA_DIR / "projects" / str(int(a[0]))
    try:
        if command.command == "fork":
            pid, _ = apphandlers.save(uid, project[1] + " copy", (folder / f"v{project[2]}.zip").read_bytes())
            return await m.answer(f"নতুন project #{pid}")
        old, new = (apkbuild.read_zip((folder / f"v{int(v)}.zip").read_bytes()) for v in a[1:3])
        out = []
        for name in sorted(set(old) | set(new)):
            out += difflib.unified_diff(old.get(name, b"").decode("utf-8", "ignore").splitlines(),
                                        new.get(name, b"").decode("utf-8", "ignore").splitlines(), name, name, lineterm="")
        await m.answer_document(BufferedInputFile(("\n".join(out) or "পার্থক্য নেই").encode(), "changes.diff"))
    except (OSError, ValueError):
        await m.answer("version পাওয়া যায়নি")

@p.message(Command("bug"))
async def bug(m: Message, command: CommandObject, bot: Bot):
    a = (command.args or "").split(maxsplit=1)
    if len(a) != 2 or not a[0].isdigit():
        return await m.answer("/bug ProjectID কী সমস্যা হচ্ছে")
    if not core.within_quota(m.from_user.id, 0):
        return
    await bot.send_message(config.OWNER_ID, f"🐞 User {m.from_user.id}, project #{a[0]}: {a[1][:1500]}")
    await m.answer("Owner-কে জানানো হয়েছে। নিজের project হলে /edit দিয়ে ঠিক করতে পারেন।")

def build_block(uid):
    """Reason why this user may not build now, or None."""
    if uid == config.OWNER_ID:
        return None
    today = str(core.now().date())
    total = q("SELECT COUNT(*) FROM builds WHERE user=?", uid)[0][0]
    daily = q("SELECT COUNT(*) FROM builds WHERE user=? AND day=?", uid, today)[0][0]
    size = sum(f.stat().st_size for (pid,) in q("SELECT id FROM projects WHERE owner=?", uid)
               for f in (config.DATA_DIR / "projects" / str(pid)).glob("*.zip"))
    if limits.get("app_credits") and total >= limits.get("app_credits"):
        return "App credit শেষ"
    month = q("SELECT COUNT(*) FROM builds WHERE user=? AND day LIKE ?", uid, today[:7] + "%")[0][0]
    if limits.get("builds_month") and month >= limits.get("builds_month"):
        return "এই মাসের build সীমা শেষ"
    import member
    if member.daily_builds(uid) and daily >= member.daily_builds(uid):
        return "আজকের build সীমা শেষ"
    if limits.get("storage_mb") and size > limits.get("storage_mb") * 1_000_000:
        return "Storage সীমা শেষ"
    return None
