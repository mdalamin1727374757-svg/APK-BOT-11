"""Statistics, custom buttons, export/import, reset, cancel."""
import io, json
from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import BufferedInputFile, CallbackQuery, Message
import apphandlers, backup, config, core
from db import con, q
from keyboards import kb

x = Router()
owner = F.from_user.id == config.OWNER_ID
waiting = {}
TABLES = {"settings": 2, "perms": 4, "buttons": 3}  # no users, keys or projects

def export_spec():
    return json.dumps({t: q(f"SELECT * FROM {t}") for t in TABLES}, ensure_ascii=False, indent=1)

def parse_spec(text):
    spec = json.loads(text)
    for table, width in TABLES.items():
        for row in spec[table]:
            if len(row) != width or not all(isinstance(v, (str, int)) for v in row):
                raise ValueError(f"{table} ভুল")
    return spec

def apply_spec(spec, replace=False):
    """spec=None resets to defaults. Users, API keys, projects and audit log stay."""
    backup.create("pre_change")
    con.execute("BEGIN")
    try:
        for table, width in TABLES.items():
            if spec is None or replace:
                con.execute(f"DELETE FROM {table}")
            if spec:
                con.executemany(f"INSERT OR REPLACE INTO {table} VALUES({','.join('?' * width)})", spec[table])
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise

def stats():
    day = str(core.now().date())
    one = lambda sql, *a: q(sql, *a)[0][0]
    return (f"User: {one('SELECT COUNT(*) FROM users')}\nProject: {one('SELECT COUNT(*) FROM projects')}\n"
            f"আজ token: {one('SELECT COALESCE(SUM(tokens),0) FROM usage WHERE day=?', day)}\n"
            f"এই মাসে: {one('SELECT COALESCE(SUM(tokens),0) FROM usage WHERE day LIKE ?', day[:7] + '%')}\n"
            f"Active group/channel: {one('SELECT COUNT(*) FROM chats WHERE status=?', 'active')}")

@x.message(Command("stats"), owner)
async def show_stats(m: Message):
    await m.answer(stats())

@x.callback_query(F.data == "stats", owner)
async def stats_button(c: CallbackQuery):
    await c.message.answer(stats())
    await c.answer()

@x.message(Command("addbutton", "delbutton", "movebutton"), owner)
async def buttons(m: Message, command: CommandObject):
    args = (command.args or "").strip()
    if command.command == "addbutton" and "|" in args:
        label, value = (s.strip() for s in args.split("|", 1))
        if label and value:
            q("INSERT OR REPLACE INTO buttons VALUES(?,?,(SELECT COALESCE(MAX(pos),0)+1 FROM buttons))", label[:40], value)
        else:
            return await m.answer("নাম ও লেখা দুটোই দিন")
    elif command.command == "delbutton" and args:
        q("DELETE FROM buttons WHERE label=?", args)
    elif command.command == "movebutton" and args.rsplit(" ", 1)[-1].isdigit() and " " in args:
        label, pos = args.rsplit(" ", 1)
        q("UPDATE buttons SET pos=? WHERE label=?", int(pos), label)
    else:
        return await m.answer("/addbutton নাম | লেখা বা https লিংক\n/delbutton নাম\n/movebutton নাম ক্রম")
    core.audit(m.from_user.id, command.command, "", args)
    await m.answer("সম্পন্ন। /start দিয়ে দেখুন।")

@x.callback_query(F.data.startswith("btn:"))
async def custom(c: CallbackQuery):
    row = q("SELECT value FROM buttons WHERE rowid=?", int(c.data[4:]))
    if row:
        await c.message.answer(row[0][0])
    await c.answer()

@x.message(Command("export"), owner)
async def export(m: Message):
    await m.answer_document(BufferedInputFile(export_spec().encode(), "spec.json"),
                            caption="Import করতে এই ফাইলে reply করে /import লিখুন।")

@x.message(Command("import", "reset"), owner, F.chat.type == "private")
async def change(m: Message, command: CommandObject, bot: Bot):
    spec = None
    if command.command == "import":
        d = m.reply_to_message and m.reply_to_message.document
        if not d or (d.file_size or 0) > 1_000_000:
            return await m.answer("spec.json ফাইলে reply করে /import লিখুন।")
        try:
            spec = parse_spec((await bot.download(d)).read())
        except (ValueError, KeyError, TypeError):
            return await m.answer("ফাইলটি সঠিক নয়।")
    waiting[m.from_user.id] = (command.command, spec)
    await m.answer(f"{command.command} নিশ্চিত করুন (আগে backup নেওয়া হবে)",
                   reply_markup=kb([("✅ Confirm", "xok"), ("বাতিল", "home")]))

@x.callback_query(F.data == "xok", owner)
async def confirmed(c: CallbackQuery):
    item = waiting.pop(c.from_user.id, None)
    if item:
        apply_spec(item[1])
        core.audit(c.from_user.id, item[0], "", "applied")
    await c.message.edit_text("সম্পন্ন" if item else "মেয়াদ শেষ")

@x.message(Command("cancel"))
async def cancel(m: Message):
    task = apphandlers.tasks.get(m.from_user.id)
    if task:
        task.cancel()
    await m.answer("Build বাতিল করা হলো।" if task else "কোনো build চলছে না।")
