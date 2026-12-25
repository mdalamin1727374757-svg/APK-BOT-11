"""Request -> app name -> logo -> APK. No other questions."""
import io
from aiogram import Bot, F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from PIL import Image
import apphandlers, appwriter, core, limits
from keyboards import kb

f = Router()

async def ask_name(m, state, request=None, assets=None):
    await state.set_state("appname")
    await state.set_data({"request": request, "assets": assets})
    await m.answer("অ্যাপের নাম কী হবে?", reply_markup=kb([("বাতিল", "home")]))

@f.message(StateFilter("appname"), F.text, ~F.text.startswith("/"))
async def got_name(m: Message, state: FSMContext):
    await state.update_data(name=m.text.strip()[:30])
    await state.set_state("applogo")
    await m.answer("অ্যাপের লোগোর ছবি পাঠান।", reply_markup=kb([("লোগো ছাড়াই বানান", "nologo")], [("বাতিল", "home")]))

def to_icon(data):
    img = Image.open(io.BytesIO(data))
    if img.width * img.height > 40_000_000:
        raise ValueError("too large")
    img = img.convert("RGBA")
    side = min(img.size)
    left, top = (img.width - side) // 2, (img.height - side) // 2
    out = io.BytesIO()
    img.crop((left, top, left + side, top + side)).resize((192, 192)).save(out, "PNG")
    return out.getvalue()

@f.message(StateFilter("applogo"), F.photo | F.document.mime_type.startswith("image/"))
async def got_logo(m: Message, state: FSMContext, bot: Bot):
    item = m.photo[-1] if m.photo else m.document
    try:
        icon = to_icon((await bot.download(item)).read())
    except Exception:
        return await m.answer("ছবিটি পড়া গেল না। অন্য ছবি পাঠান।")
    await make(m, m.from_user.id, state, icon)

@f.callback_query(StateFilter("applogo"), F.data == "nologo")
async def no_logo(c: CallbackQuery, state: FSMContext):
    await c.answer()
    await make(c.message, c.from_user.id, state, None)

async def make(m, uid, state, icon):
    data = await state.get_data()
    await state.clear()
    name, assets, request = data["name"], data["assets"], data["request"]
    feature = "general_builder" if request else "zip"
    if not (core.allowed(uid, m.chat.id, feature) and core.allowed(uid, m.chat.id, "apk")):
        return await m.answer("APK বানানোর অনুমতি নেই। Owner-এর সাথে যোগাযোগ করুন।")
    if uid in apphandlers.tasks:
        return await m.answer("আগের অ্যাপটি এখনো তৈরি হচ্ছে।")
    owned = len(apphandlers.q("SELECT 1 FROM projects WHERE owner=?", uid))
    if uid != apphandlers.config.OWNER_ID and limits.get("project_limit") and owned >= limits.get("project_limit"):
        return await m.answer("অ্যাপ সংখ্যার সীমা শেষ। 'আমার অ্যাপ' থেকে একটি মুছুন।")
    try:
        if request:
            await m.answer("অ্যাপ বানাচ্ছি, একটু অপেক্ষা করুন...")

            size = max(core.user(uid)["tokens"], 6000)
            assets = await appwriter.write_app(
                f"App name: {name}\n{request}", size, limits.get("max_files"), m.answer,
                lambda n: core.add_usage(uid, n), lambda n: core.within_quota(uid, n))
        if icon:
            assets["app-icon.png"] = icon
        await apphandlers.offer(m, uid, name, assets=assets)
        await apphandlers.run_build(uid, m)
    except Exception as e:
        await m.answer(f"ব্যর্থ: {e}")
