"""Owner-set limits and the user-count gate."""
from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery
import ai, config
from db import q

NAMES = {"max_users": "সর্বোচ্চ কতজন user (0 = সীমা নেই)", "daily_default": "প্রতি user-এর দৈনিক token (0 = সীমা নেই)",
         "task_max": "প্রতি টাস্কে সর্বোচ্চ token", "max_files": "এক অ্যাপে সর্বোচ্চ ফাইল",
         "monthly": "প্রতি user-এর মাসিক token (0 = সীমা নেই)",
         "price": "প্রতি 10 লাখ token-এর দাম (টাকা)", "cost_cap": "প্রতি user-এর মাসিক খরচ সীমা, টাকা (0 = নেই)",
         "app_credits": "প্রতি user মোট কয়টি build (0 = সীমা নেই)", "builds_day": "দৈনিক build (0 = সীমা নেই)",
         "storage_mb": "প্রতি user storage MB (0 = সীমা নেই)",
         "builds_premium": "Premium-এর দৈনিক build (0 = সীমা নেই)",
         "builds_month": "মাসিক build (0 = সীমা নেই)", "project_limit": "প্রতি user অ্যাপ সংখ্যা (0 = সীমা নেই)"}
DEFAULTS = {"max_users": 0, "daily_default": 50000, "task_max": 32000, "max_files": 40, "monthly": 0, "price": 0, "cost_cap": 0, "app_credits": 0, "builds_day": 5, "storage_mb": 200, "builds_premium": 30, "builds_month": 0, "project_limit": 0}

def get(key):
    row = q("SELECT value FROM settings WHERE key=?", key)
    return row[0][0] if row else DEFAULTS[key]

def admit(uid):
    if uid == config.OWNER_ID or q("SELECT 1 FROM users WHERE id=?", uid):
        return True
    count = q("SELECT COUNT(*) FROM users WHERE id!=?", config.OWNER_ID)[0][0]
    if get("max_users") and count >= get("max_users"):
        return False
    q("INSERT INTO users(id,daily) VALUES(?,?)", uid, get("daily_default"))
    return True

class Gate(BaseMiddleware):
    async def __call__(self, handler, event, data):
        user = event.from_user
        import control
        if user and (reason := control.blocked(user.id)):
            private = isinstance(event, CallbackQuery) or event.chat.type == "private"
            if reason != "flood" and private:
                await event.answer(reason)
            return
        callback = isinstance(event, CallbackQuery)
        chat = event.message.chat if callback else event.chat
        # ordinary group talk must not use up user slots
        relevant = callback or chat.type == "private" or (event.text or "").startswith("/")
        if user and relevant and not admit(user.id):
            if callback:
                return await event.answer("User সীমা পূর্ণ।", show_alert=True)
            return await event.answer("User সীমা পূর্ণ। Owner-এর সাথে যোগাযোগ করুন।")
        if user:
            ai.current_user.set(user.id)
        return await handler(event, data)
