import hashlib
from datetime import datetime, timezone
import config
from db import q

FEATURES = ["ai_builder", "general_builder", "zip", "apk", "chat", "admin_panel"]
USER_DEFAULT = {"ai_builder", "general_builder", "zip", "chat", "apk"}

def now():
    return datetime.now(timezone.utc)

def user(uid):
    row = q("SELECT value FROM settings WHERE key='daily_default'")
    q("INSERT OR IGNORE INTO users(id,daily) VALUES(?,?)", uid, row[0][0] if row else 50000)
    role, tokens, daily = q("SELECT role,tokens,daily FROM users WHERE id=?", uid)[0]
    return {"role": "owner" if uid == config.OWNER_ID else role, "tokens": tokens, "daily": daily}

def rule(scope, sid, feature):
    r = q("SELECT allow FROM perms WHERE scope=? AND id=? AND feature=?", scope, sid, feature)
    return bool(r[0][0]) if r else None

def allowed(uid, chat_id, feature):
    """Owner > Kill-Switch > User > Chat > Role default > Deny"""
    if uid == config.OWNER_ID:
        return True
    if rule("kill", 0, feature) is False:
        return False
    for scope, sid in (("user", uid), ("chat", chat_id)):
        r = rule(scope, sid, feature)
        if r is not None:
            return r
    return user(uid)["role"] == "admin" or feature in USER_DEFAULT

def audit(actor, action, old, new):
    last = q("SELECT hash FROM audit ORDER BY n DESC LIMIT 1")
    t = now().isoformat(timespec="seconds")
    h = hashlib.sha256(repr((last[0][0] if last else "", t, actor, action, old, new)).encode()).hexdigest()
    q("INSERT INTO audit(time,actor,action,old,new,hash) VALUES(?,?,?,?,?,?)",
      t, actor, action, str(old), str(new), h)

def used_today(uid):
    return q("SELECT COALESCE(SUM(tokens),0) FROM usage WHERE day=? AND user=?", str(now().date()), uid)[0][0]

def add_usage(uid, n):
    q("INSERT INTO usage VALUES(?,?,?)", str(now().date()), uid, n)

def within_quota(uid, estimate):
    if uid == config.OWNER_ID:
        return True
    row = q("SELECT value FROM settings WHERE key='monthly'")
    month = q("SELECT COALESCE(SUM(tokens),0) FROM usage WHERE day LIKE ? AND user=?",
              str(now().date())[:7] + "%", uid)[0][0]
    if row and row[0][0] and month + estimate > row[0][0]:
        return False
    conf = dict(q("SELECT key,value FROM settings WHERE key IN ('price','cost_cap')"))
    if conf.get("cost_cap") and (month + estimate) * conf.get("price", 0) / 1_000_000 > conf["cost_cap"]:
        return False
    daily = user(uid)["daily"]
    return daily == 0 or used_today(uid) + estimate <= daily
