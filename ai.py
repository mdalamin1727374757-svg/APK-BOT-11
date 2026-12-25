import asyncio, contextvars, logging, time
import aiohttp
import config
import vault
from db import q

current_user = contextvars.ContextVar("current_user", default=0)

class Busy(RuntimeError):
    def __init__(self, message, wait):
        super().__init__(message)
        self.wait = wait

async def _retry(*args):
    args, waits = list(args), 0
    while True:
        try:
            return await _call(*args)
        except TooBig:
            args[-1] //= 2          # max_tokens is the last argument
        except Busy as e:
            waits += 1
            if waits == 4:
                raise
            await asyncio.sleep(e.wait)

truncated = contextvars.ContextVar("truncated", default=True)

class TooBig(RuntimeError):
    pass

async def _call(url, key, model, limit_field, system, prompt, max_tokens):
    body = {"model": model, limit_field: max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]}
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=180)) as s:
        async with s.post(url, json=body, headers={"Authorization": f"Bearer {key}"}) as r:
            if r.status in (429, 503):
                try:
                    wait = float(r.headers.get("retry-after", 20))
                except ValueError:
                    wait = 20
                raise Busy(f"HTTP {r.status} (ফ্রি সীমা পূর্ণ)", min(wait, 65))
            if r.status in (400, 413) and max_tokens > 1500:
                raise TooBig(f"HTTP {r.status}")
            if r.status != 200:
                raise RuntimeError(f"HTTP {r.status}")
            data = await r.json()
    truncated.set(data["choices"][0].get("finish_reason") == "length")
    text = data["choices"][0]["message"].get("content")
    if not text:
        raise RuntimeError("খালি উত্তর (token limit বাড়ান)")
    return text, data.get("usage", {}).get("total_tokens") or (len(prompt) + len(text)) // 3

cooling = {}            # provider -> time until which it goes to the back of the queue
on_invalid_key = None   # set by main.py to warn the owner
warned = set()

def pref(key):
    row = q("SELECT value FROM prefs WHERE key=?", key)
    return row[0][0] if row else ""

def order():
    names = [p[0] for p in config.PROVIDERS]
    saved = [n for n in pref("ai_order").split(",") if n in names]
    return saved + [n for n in names if n not in saved]

def record(name, error=""):
    q("INSERT OR IGNORE INTO ai_stats VALUES(?,0,0,'')", name)
    column = "fail" if error else "ok"
    q(f"UPDATE ai_stats SET {column}={column}+1, last_error=? WHERE name=?", error[:100], name)

def queue():
    by_name = {p[0]: p for p in config.PROVIDERS}
    names = [n for n in order() if pref(f"off:{n}") != "1"]
    return [by_name[n] for n in sorted(names, key=lambda n: cooling.get(n, 0) > time.monotonic())]

async def ask(system, prompt, max_tokens):
    """Gemini -> Groq -> OpenAI. Providers without a key are skipped."""
    errors = []
    row = q("SELECT value FROM prefs WHERE key=?", f"lang:{current_user.get()}")
    if row and row[0][0]:
        system += f" Write explanations in {row[0][0]}."
    for name, url, key, model, field in queue():
        try:
            key = vault.get(f"u{current_user.get()}:{name}") or vault.get(name) or key
        except Exception:
            logging.warning("%s: saved key unreadable", name)
        if not key:
            continue
        try:
            result = await _retry(url, key, model, field, system, prompt, max_tokens)
            record(name)
            cooling.pop(name, None)
            return result
        except Exception as e:
            logging.warning("%s failed: %s", name, e)
            record(name, str(e) or type(e).__name__)
            cooling[name] = time.monotonic() + 300
            if str(e) in ("HTTP 401", "HTTP 403") and name not in warned and on_invalid_key:
                warned.add(name)
                await on_invalid_key(name)
            errors.append(f"{name}: {e or type(e).__name__}")
    raise RuntimeError("; ".join(errors) or "কোনো API key নেই। Owner Panel > API Keys থেকে বসান।")
