"""Free / Premium / VIP with expiry, and support tickets."""
from datetime import timedelta
from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import Message
import config, core, limits
from db import q

mb = Router()
owner = F.from_user.id == config.OWNER_ID

def plan(uid):
    row = q("SELECT value FROM prefs WHERE key=?", f"plan:{uid}")
    if row:
        name, until = row[0][0].split("|")
        if until >= str(core.now().date()):
            return name, until
    return "free", ""

def daily_builds(uid):
    """0 means unlimited."""
    name = plan(uid)[0]
    return 0 if name == "vip" else limits.get("builds_premium" if name == "premium" else "builds_day")

@mb.message(Command("setplan"), owner)
async def setplan(m: Message, command: CommandObject):
    a = (command.args or "").split()
    if len(a) != 3 or not a[0].isdigit() or a[1] not in ("free", "premium", "vip") or not a[2].isdigit() or int(a[2]) > 3650:
        return await m.answer("/setplan ID free|premium|vip দিন\nযেমন: /setplan 12345 premium 30")
    until = str(core.now().date() + timedelta(days=int(a[2])))
    q("INSERT OR REPLACE INTO prefs VALUES(?,?)", f"plan:{a[0]}", f"{a[1]}|{until}")
    core.audit(m.from_user.id, "setplan", a[0], f"{a[1]} {until}")
    await m.answer(f"{a[0]}: {a[1]}, {until} পর্যন্ত")

@mb.message(Command("myplan"))
async def myplan(m: Message):
    name, until = plan(m.from_user.id)
    n = daily_builds(m.from_user.id)
    await m.answer(f"Plan: {name} {until}\nদৈনিক build: {n or 'সীমা নেই'}")

@mb.message(Command("support"), F.chat.type == "private")
async def support(m: Message, command: CommandObject, bot: Bot):
    if not command.args:
        return await m.answer("/support আপনার সমস্যা")
    await bot.send_message(config.OWNER_ID, f"🎫 {m.from_user.id}: {command.args[:1500]}\nউত্তর: /reply {m.from_user.id} বার্তা")
    await m.answer("পাঠানো হয়েছে।")

@mb.message(Command("reply"), owner)
async def reply(m: Message, command: CommandObject, bot: Bot):
    a = (command.args or "").split(maxsplit=1)
    if len(a) != 2 or not a[0].isdigit():
        return await m.answer("/reply ID বার্তা")
    try:
        await bot.send_message(int(a[0]), f"Support: {a[1][:3000]}")
        await m.answer("পাঠানো হয়েছে")
    except Exception:
        await m.answer("পাঠানো যায়নি")
