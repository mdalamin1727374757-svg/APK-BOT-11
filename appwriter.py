"""Large apps are written file by file, so one AI reply does not limit the app size."""
import json, os, re
from ai import ask, truncated

RULES = ("The app runs from file:// inside an Android WebView: plain HTML/CSS/classic JS only, no ES modules, "
         "no fetch of local files, no CDN, mobile-first, localStorage for data, never embed API keys.")
END = "<<END>>"

def safe(path):
    return bool(re.fullmatch(r"[A-Za-z0-9_\-]+(/[A-Za-z0-9_\-]+)*\.(html|css|js|json|svg)", path))

async def write_app(request, per_call, max_files, progress, on_usage, can_continue, existing=None):
    """Returns {path: bytes}. Raises instead of returning a half-written app."""
    files = dict(existing or {})

    async def call(system, prompt):
        if not can_continue(per_call + len(prompt) // 3):
            raise RuntimeError("Auto-Pause: token quota যথেষ্ট নয়। Owner-কে সীমা বাড়াতে বলুন।")
        text, used = await ask(system, prompt, per_call)
        on_usage(used)
        return text

    request = request[:14000]   # long requests exhaust free token limits
    current = "Existing files: " + ", ".join(files) if files else "New app."
    reply = await call(
        f"You are the app architect. {RULES} Reply with JSON only: "
        '{"design": "shared names, data model, how files connect", "files": [{"path": "index.html", "purpose": "..."}]}. '
        f"List only files to create or rewrite, at most {max_files}, each small and focused (under 250 lines; split CSS and JS from HTML).",
        f"{current}\nRequest: {request}")
    try:
        plan = json.loads(reply[reply.index("{"):reply.rindex("}") + 1])
    except ValueError:
        reply = await call("Repair this into valid JSON. Output JSON only.", reply)
        plan = json.loads(reply[reply.index("{"):reply.rindex("}") + 1])
    todo = [f for f in plan["files"] if safe(f["path"])]
    if not todo:
        raise RuntimeError("ফাইলের পরিকল্পনা পাওয়া যায়নি")
    if len(todo) > max_files:
        raise RuntimeError(f"অ্যাপে {len(todo)}টি ফাইল লাগবে, সীমা {max_files}। Limit বাড়ান।")
    overview = json.dumps(plan, ensure_ascii=False)
    for n, item in enumerate(todo, 1):
        path, out = item["path"], ""
        await progress(f"ফাইল {n}/{len(todo)}: {path}")
        context = "".join(f"\n=== {k}\n{v.decode('utf-8', 'ignore')}" for k, v in files.items() if k != path and k.endswith((".html", ".css", ".js", ".json", ".svg")))
        old = files.get(path, b"").decode("utf-8", "ignore")
        for _ in range(8):
            more = f"\nContinue exactly after this, no repetition:\n{out[-3000:]}" if out else ""
            text = await call(
                f"Write the complete file {path}. {RULES} Output only file content, then {END} when the file is finished.",
                f"Request: {request}\nPlan: {overview}\nOther files:{context[-20000:]}\nCurrent version:\n{old}{more}")
            text = re.sub(r"^\s*```\w*\n|\n```\s*(?=(<<END>>)?\s*$)", "", text)
            # some models restart the file instead of continuing it
            out = text if out and text.lstrip().lower().startswith("<!doctype") else out + text
            body = out.split(END)[0].rstrip()
            closed = path.endswith(".html") and body.lower().endswith("</html>")
            done = not truncated.get() and (not path.endswith(".html") or closed)
            if END in out or closed or (done and body):
                break
        else:
            # never give up with nothing: build a smaller, complete single-file app
            await progress("অ্যাপটি বড়, তাই ছোট সংস্করণ বানাচ্ছি (কিছু ফিচার বাদ পড়বে)")
            small = await call(
                f"Write a SMALL but fully working single-file index.html, under 200 lines. {RULES} Only the core "
                "features. Output only the file.", f"Request: {request[:4000]}")
            found = re.search(r"(<!doctype html|<html).*</html>", small, re.S | re.I)
            if not found:
                raise RuntimeError("AI সম্পূর্ণ কোড দিতে পারেনি। Gemini key যোগ করে আবার চেষ্টা করুন।")
            return {"index.html": found.group(0).encode()}
        code = out.split(END)[0].rstrip()
        review = "" if os.getenv("AGENT_TEAM") != "1" else await call(
            f"You are a strict code reviewer. {RULES} Find syntax errors, undefined names, broken references "
            f"and missing features. If correct reply exactly OK. Otherwise output the whole corrected file, then {END}.",
            f"Request: {request}\nPlan: {overview}\nOther files:{context[-20000:]}\nFile {path}:\n{code}")
        if END in review:
            code = re.sub(r"^\s*```\w*\n|\n```\s*$", "", review.split(END)[0].strip())
        files[path] = code.encode()
        for ref in missing(files):
            if len(todo) < max_files and all(t["path"] != ref for t in todo):
                todo.append({"path": ref, "purpose": "referenced by another file"})
    if missing(files):
        raise RuntimeError("কিছু ফাইল বাকি: " + ", ".join(missing(files)))
    if "index.html" not in files:
        raise RuntimeError("index.html তৈরি হয়নি")
    return files

def missing(files):
    """Local scripts and stylesheets that HTML files point to but do not exist."""
    out = []
    for name, body in files.items():
        if name.endswith(".html"):
            base = name.rpartition("/")[0]
            for ref in re.findall(r'<(?:script|link)\b[^>]*?(?:src|href)="([^":?#]+\.(?:js|css))"',
                                  body.decode("utf-8", "ignore")):
                path = "/".join(x for x in (base, ref.removeprefix("./")) if x)
                if safe(path) and path not in files and path not in out:
                    out.append(path)
    return out

def preview(assets):
    """Inline local CSS/JS so the preview works as a single file."""
    html = assets["index.html"].decode("utf-8", "ignore")
    def inline(tag):
        def repl(m):
            body = assets.get(m.group(1).removeprefix("./"))
            return f"<{tag}>{body.decode('utf-8', 'ignore')}</{tag}>" if body is not None else m.group(0)
        return repl
    html = re.sub(r'<link\b[^>]*href="([^"]+\.css)"[^>]*>', inline("style"), html)
    return re.sub(r'<script\b[^>]*src="([^"]+\.js)"[^>]*>\s*</script>', inline("script"), html).encode()
