import asyncio
import test_core  # sets the environment
import ai, config, control
from db import q

def test_failover_order_disable_and_stats(monkeypatch):
    q("DELETE FROM prefs"); q("DELETE FROM ai_stats"); ai.cooling.clear(); ai.warned.clear()
    monkeypatch.setattr(config, "PROVIDERS", [(n, n, "k", "m", "f") for n in ("Gemini", "Groq", "OpenAI")])
    calls, alerts = [], []
    async def fake(url, *a):
        calls.append(url)
        if url == "Gemini":
            raise RuntimeError("HTTP 401")
        return url, 1
    async def alert(name):
        alerts.append(name)
    monkeypatch.setattr(ai, "_call", fake)
    monkeypatch.setattr(ai, "on_invalid_key", alert)
    assert asyncio.run(ai.ask("s", "p", 10))[0] == "Groq"
    assert asyncio.run(ai.ask("s", "p", 10))[0] == "Groq"
    assert calls == ["Gemini", "Groq", "Groq"] and alerts == ["Gemini"]
    control.set_flag("off:Groq", "1")
    assert asyncio.run(ai.ask("s", "p", 10))[0] == "OpenAI"
    assert q("SELECT ok FROM ai_stats WHERE name='Groq'")[0][0] == 2

def test_ban_maintenance_flood():
    q("DELETE FROM prefs"); control._hits.clear()
    control.set_flag("ban:5", "1")
    assert control.blocked(5) and not control.blocked(config.OWNER_ID)
    assert [control.blocked(6, now=1.0) for _ in range(21)][-1] == "flood"
    assert control.blocked(6, now=20.0) is None
    control.set_flag("maintenance", "1")
    assert control.blocked(7)
    control.set_flag("maintenance", "0")

def test_plans_expire():
    import member
    q("DELETE FROM prefs"); q("DELETE FROM settings")
    assert member.daily_builds(9) == 5
    q("INSERT OR REPLACE INTO prefs VALUES('plan:9','vip|2999-01-01')")
    assert member.daily_builds(9) == 0
    q("INSERT OR REPLACE INTO prefs VALUES('plan:9','premium|2000-01-01')")
    assert member.plan(9)[0] == "free"
