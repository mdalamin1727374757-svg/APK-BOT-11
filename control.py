"""Owner controls: AI providers, ban, maintenance, broadcast, flood protection."""
import asyncio, logging, time
from collections import defaultdict, deque
from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, Message
import ai, config, core
from db import q
from keyboards import kb

c = Router()
owner = F.from_user.id == config.OWNER_ID
_hits = defaultdict(deque)
_draft = {}

def flag(key):
    row = q("SELECT value FROM prefs WHERE key=?", key)
    return row[0][0] if row else ""

def set_flag(key, value):
    q("INSERT OR REPLACE INTO prefs VALUES(?,?)", key, value)

def blocked(uid, now=None):
    """Why this user is refused, or None. 'flood' is dropped silently."""
    if uid == config.OWNER_ID:
        return None
    if flag(f"ban:{uid}") == "1":
        return "আপনাকে ব্লক করা হয়েছে।"
    if flag("maintenance") == "1":
        return "রক্ষণাবেক্ষণ চলছে, পরে চেষ্টা করুন।"
    now = time.monotonic() if now is None else now
    hits = _hits[uid]
    while hits and now - hits[0] > 10:
        hits.popleft()
    hits.append(now)
    return "flood" if len(hits) > 20 else None

def provider_menu():
    stats = {r[0]: r[1:] for r in q("SELECT name,ok,fail,last_error FROM ai_stats")}
    lines, rows = [], []
    for name in ai.order():
        ok, fail, error = stats.get(name, (0, 0, ""))
        off = flag(f"off:{name}") == "1"
        lines.append(f"{'⛔' if off else '✅'} {name}: সফল {ok}, ব্যর্থ {fail}" + (f"\n   শেষ error: {error}" if error else ""))
        rows.append([(f"{'চালু' if off else 'বন্ধ'} করুন: {name}", f"pt:{name}"), ("⬆️ আগে নিন", f"pu:{name}")])
    return "AI ক্রম (উপর থেকে চেষ্টা হয়):\n" + "\n".join(lines), kb(*rows, [("⬅️ Menu", "home")])

@c.message(Command("providers"), owner)
async def providers(m: Message):
    text, markup = provider_menu()
    await m.answer(text, reply_markup=markup)

@c.callback_query(F.data.regexp(r"^p[tu]:"), owner)
async def provider_change(cb: CallbackQuery):
    action, name = cb.data.split(":", 1)
    order = ai.order()
    if name not in order:
        return await cb.answer()
    if action == "pt":
        set_flag(f"off:{name}", "0" if flag(f"off:{name}") == "1" else "1")
    else:
        i = order.index(name)
        if i:
            order[i - 1], order[i] = order[i], order[i - 1]
        set_flag("ai_order", ",".join(order))
    core.audit(cb.from_user.id, "provider", action, name)
    text, markup = provider_menu()
    await cb.message.edit_text(text, reply_markup=markup)

@c.message(Command("ban", "unban"), owner)
async def ban(m: Message, command: CommandObject):
    arg = (command.args or "").strip()
    if not arg.isdigit() or int(arg) == config.OWNER_ID:
        return await m.answer("/ban ID অথবা /unban ID")
    set_flag(f"ban:{arg}", "1" if command.command == "ban" else "0")
    core.audit(m.from_user.id, command.command, "", arg)
    await m.answer("সম্পন্ন")

@c.message(Command("maintenance"), owner)
async def maintenance(m: Message, command: CommandObject):
    if command.args not in ("on", "off"):
        return await m.answer("/maintenance on|off")
    set_flag("maintenance", "1" if command.args == "on" else "0")
    core.audit(m.from_user.id, "maintenance", "", command.args)
    await m.answer("সম্পন্ন")

@c.message(Command("broadcast"), owner, F.chat.type == "private")
async def broadcast(m: Message, command: CommandObject):
    if not command.args:
        return await m.answer("/broadcast বার্তা")
    _draft[m.from_user.id] = command.args
    await m.answer(f"সবাইকে পাঠাব?\n\n{command.args[:1000]}", reply_markup=kb([("✅ পাঠান", "bc"), ("বাতিল", "home")]))

@c.callback_query(F.data == "bc", owner)
async def send_broadcast(cb: CallbackQuery, bot: Bot):
    text = _draft.pop(cb.from_user.id, None)
    if not text:
        return await cb.answer("মেয়াদ শেষ")
    await cb.answer("পাঠানো হচ্ছে")
    sent = failed = 0
    for (uid,) in q("SELECT id FROM users WHERE id!=?", config.OWNER_ID):
        try:
            await bot.send_message(uid, text)
            sent += 1
        except Exception:
            logging.info("broadcast failed for %s", uid)
            failed += 1
        await asyncio.sleep(0.05)
    core.audit(cb.from_user.id, "broadcast", "", f"{sent} sent")
    await cb.message.answer(f"পাঠানো: {sent}, ব্যর্থ: {failed}")
