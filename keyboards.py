from aiogram.types import InlineKeyboardButton as B, InlineKeyboardMarkup as M
from db import q

def kb(*rows):
    return M(inline_keyboard=[[B(text=t, url=d) if d.startswith("https://") else B(text=t, callback_data=d) for t, d in r] for r in rows])

def main_menu(owner):
    rows = [[("📱 অ্যাপ বানান", "new")], [("📂 আমার অ্যাপ", "apps"), ("❓ সাহায্য", "help")]]
    for rowid, label, value in q("SELECT rowid,label,value FROM buttons ORDER BY pos"):
        link = value.startswith("https://") and " " not in value
        rows.append([(label, value if link else f"btn:{rowid}")])
    if owner:
        rows.append([("⚙️ Owner Panel", "owner")])
    return kb(*rows)

def settings_menu():
    return kb(*[[(f"{n // 1000}k", f"tok:{n}") for n in (2000, 4000, 8000)],
                [("16k", "tok:16000"), ("32k", "tok:32000")], [("⬅️ Menu", "home")]])
