import sqlite3
from config import DATA_DIR

DATA_DIR.mkdir(parents=True, exist_ok=True)
con = sqlite3.connect(DATA_DIR / "bot.db", isolation_level=None)
con.executescript("""
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, role TEXT DEFAULT 'user',
  tokens INTEGER DEFAULT 4000, daily INTEGER DEFAULT 50000);
CREATE TABLE IF NOT EXISTS perms(scope TEXT, id INTEGER, feature TEXT, allow INTEGER,
  PRIMARY KEY(scope,id,feature));
CREATE TABLE IF NOT EXISTS secrets(name TEXT PRIMARY KEY, blob BLOB);
CREATE TABLE IF NOT EXISTS projects(id INTEGER PRIMARY KEY, owner INTEGER, name TEXT, version INTEGER);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value INTEGER);
CREATE TABLE IF NOT EXISTS buttons(label TEXT PRIMARY KEY, value TEXT, pos INTEGER);
CREATE TABLE IF NOT EXISTS prefs(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS builds(day TEXT, user INTEGER);
CREATE TABLE IF NOT EXISTS ai_stats(name TEXT PRIMARY KEY, ok INTEGER, fail INTEGER, last_error TEXT);
CREATE TABLE IF NOT EXISTS chats(id INTEGER PRIMARY KEY, title TEXT, status TEXT);
CREATE TABLE IF NOT EXISTS usage(day TEXT, user INTEGER, tokens INTEGER);
CREATE TABLE IF NOT EXISTS audit(n INTEGER PRIMARY KEY, time TEXT, actor INTEGER,
  action TEXT, old TEXT, new TEXT, hash TEXT);
CREATE TRIGGER IF NOT EXISTS audit_u BEFORE UPDATE ON audit BEGIN SELECT RAISE(ABORT,'append only'); END;
CREATE TRIGGER IF NOT EXISTS audit_d BEFORE DELETE ON audit BEGIN SELECT RAISE(ABORT,'append only'); END;
""")

def q(sql, *args):
    return con.execute(sql, args).fetchall()
