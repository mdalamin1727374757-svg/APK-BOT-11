"""Idea / code / ZIP -> preview -> approve -> APK."""
import asyncio, hashlib, json
from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import BufferedInputFile, CallbackQuery, Message
import apkbuild, appwriter, config, core, limits, localapk
from db import q

router = Router()
drafts, tasks = {}, {}
slot = asyncio.Semaphore(1)

def doc(data, name):
    return BufferedInputFile(data, name)

def save(uid, name, source, pid=None):
    if pid is None:
        pid = q("INSERT INTO projects(owner,name,version) VALUES(?,?,0) RETURNING id", uid, name)[0][0]
    ver = q("UPDATE projects SET version=version+1 WHERE id=? RETURNING version", pid)[0][0]
    folder = config.DATA_DIR / "projects" / str(pid)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"v{ver}.zip").write_bytes(source)
    return pid, ver

async def offer(m, uid, name, assets=None, source=None, pid=None):
    """Store a new version and ask for approval before building."""
    if assets is not None:
        if pid is None:
            pid = q("INSERT INTO projects(owner,name,version) VALUES(?,?,0) RETURNING id", uid, name)[0][0]
        ver = q("SELECT version FROM projects WHERE id=?", pid)[0][0] + 1
        source = apkbuild.android_project(assets, name, pid, ver)
    pid, ver = save(uid, name, source, pid)
    drafts[uid] = (pid, name, source)
    if assets is None:
        from keyboards import kb
        await m.answer(f"Project #{pid} v{ver}: APK বানাব?", reply_markup=kb([("✅ APK বানান", "apk"), ("বাতিল", "home")]))

@router.callback_query(F.data == "apk")
async def make_apk(c: CallbackQuery):
    await c.answer()
    await run_build(c.from_user.id, c.message)

async def run_build(uid, m):
    if not core.allowed(uid, m.chat.id, "apk"):
        return await m.answer("APK বানানোর অনুমতি নেই। Owner-কে /perm দিয়ে চালু করতে বলুন।")
    if uid not in drafts or uid in tasks:
        return await m.answer("কোনো draft নেই, অথবা আগের build চলছে।")
    import pro
    if reason := pro.build_block(uid):
        return await m.answer(reason)
    pid, name, source = drafts.pop(uid)
    q("INSERT INTO builds VALUES(?,?)", str(core.now().date()), uid)
    tasks[uid] = asyncio.current_task()
    try:
        if slot.locked():
            await m.answer(f"Queue-তে রাখা হলো। আপনার আগে প্রায় {len(tasks) - 1}টি কাজ।")
        async with slot:
            files = apkbuild.read_zip(source)
            if "check_js.py" in files:  # web app: built right here, no GitHub
                prefix = "app/src/main/assets/"
                assets = {n[len(prefix):]: b for n, b in files.items() if n.startswith(prefix)}
                await m.answer("APK বানাচ্ছি...")
                import project_tools as tools
                import studio
                assets = studio.styled(assets, pid, name)
                apk = await asyncio.to_thread(localapk.build, assets, name, pid, tools.pref(f"pkg:{pid}") or None,
                                              tools.pref(f"sign:{pid}") == "own", tools.pref(f"ver:{pid}"))
                digest = hashlib.sha256(apk).hexdigest()
                await m.answer_document(doc(apk, f"app{pid}.apk"), caption=f"APK তৈরি\nSHA-256: {digest}")
                core.audit(uid, "build", pid, digest[:12])
                return
            if not apkbuild.configured():
                report = {"apk_ready": False, "reason": "native Android (Gradle) source needs the GitHub builder"}
                return await m.answer_document(doc(json.dumps(report).encode(), "build_report.json"),
                                               caption="এটি native Android source। এই সার্ভারে compile করা যায় না, তাই APK "
                                                       "তৈরি হয়নি। আইডিয়া লিখুন বা index.html-এর প্রজেক্ট দিন।")
            for attempt in range(1, 7):
                await m.answer(f"Build চলছে (চেষ্টা {attempt}/6), কয়েক মিনিট লাগতে পারে।")
                apk, log = await apkbuild.build(source)
                if apk and len(apk) > 49_000_000:
                    return await m.answer("APK 50 MB-এর বড়, তাই Telegram-এ পাঠানো যাচ্ছে না। GitHub-এর Actions পেজ থেকে নামান।")
                if apk:
                    await m.answer_document(doc(apk, f"app{pid}.apk"), caption="APK তৈরি")
                    return
                if "MALWARE_FOUND\n" in log:
                    return await m.answer("⛔ Malware scan-এ সমস্যা পাওয়া গেছে। APK বানানো হয়নি।")
                if attempt < 6:
                    if not core.within_quota(uid, 8000):
                        break
                    source, used = await apkbuild.fix_project(source, log, 8000)
                    core.add_usage(uid, used)
                    save(uid, name, source, pid)
            report = {"apk_ready": False, "log": log}
            await m.answer_document(doc(json.dumps(report, ensure_ascii=False).encode(), "build_report.json"),
                                    caption="Build ব্যর্থ। APK তৈরি হয়নি।")
    except Exception as e:
        await m.answer(f"ব্যর্থ: {e}")
    finally:
        tasks.pop(uid, None)

@router.message(Command("buildrepo"), F.from_user.id == config.OWNER_ID, F.chat.type == "private")
async def buildrepo(m: Message, command: CommandObject):
    import vault
    repo = (command.args or "").strip()
    if repo.count("/") != 1 or " " in repo:
        return await m.answer("ব্যবহার: /buildrepo username/repository")
    vault.put("repo", repo)
    try:
        await apkbuild.setup_repo()
    except Exception as e:
        return await m.answer(f"ব্যর্থ: {e}")
    core.audit(m.from_user.id, "buildrepo", "", repo)
    await m.answer("Build repository প্রস্তুত।")

def own_project(uid, pid):
    rows = q("SELECT owner,name,version FROM projects WHERE id=?", pid)
    return rows[0] if rows and uid in (rows[0][0], config.OWNER_ID) else None

@router.message(Command("projects"))
async def projects(m: Message):
    rows = q("SELECT id,name,version FROM projects WHERE owner=? ORDER BY id DESC LIMIT 20", m.from_user.id)
    await m.answer("\n".join(f"#{i} {n} (v{v})" for i, n, v in rows) or "কোনো project নেই")

@router.message(Command("rebuild", "edit"))
async def reuse(m: Message, command: CommandObject):
    uid, args = m.from_user.id, (command.args or "").split(maxsplit=1)
    project = own_project(uid, args[0]) if args else None
    if not project:
        return await m.answer("/rebuild ID [version]\n/edit ID কী বদলাবেন")
    pid, (_, name, ver) = int(args[0]), project
    folder = config.DATA_DIR / "projects" / str(pid)
    try:
        if command.command == "rebuild":
            old = int(args[1]) if len(args) > 1 else ver
            drafts[uid] = (pid, name, (folder / f"v{old}.zip").read_bytes())
            from keyboards import kb
            return await m.answer(f"v{old} build করব?", reply_markup=kb([("✅ APK বানান", "apk")]))
        files = apkbuild.read_zip((folder / f"v{ver}.zip").read_bytes())
        prefix = "app/src/main/assets/"
        old = {n[len(prefix):]: b for n, b in files.items() if n.startswith(prefix)}
        if "index.html" not in old or len(args) < 2 or not core.allowed(uid, m.chat.id, "general_builder"):
            return await m.answer("এই project বা অনুরোধে edit করা যাবে না।")
        assets = await appwriter.write_app(
            f"Change: {args[1]}. Keep everything else.", max(core.user(uid)["tokens"], 8000), limits.get("max_files"),
            m.answer, lambda n: core.add_usage(uid, n), lambda n: core.within_quota(uid, n),
            existing={k: v for k, v in old.items() if k != "app-icon.png"})
        if "app-icon.png" in old:
            assets["app-icon.png"] = old["app-icon.png"]
        await offer(m, uid, name, assets=assets, pid=pid)
        await run_build(uid, m)
    except Exception as e:
        await m.answer(f"ব্যর্থ: {e}")
