"""APK builds run on GitHub Actions (isolated runner), never on the bot server."""
import asyncio, base64, io, os, re, secrets, zipfile
import aiohttp
import vault
from ai import ask

WORKFLOW = """name: build
run-name: build ${{ inputs.job }}
on:
  workflow_dispatch:
    inputs:
      job: {required: true, type: string}
permissions: {contents: read}
jobs:
  apk:
    runs-on: ubuntu-latest
    timeout-minutes: 60
    steps:
      - uses: actions/checkout@v5
        with: {persist-credentials: false}
      - uses: actions/setup-java@v5
        with: {distribution: temurin, java-version: 17}
      - uses: gradle/actions/setup-gradle@v5
        with: {gradle-version: 8.11.1}
      - env: {JOB: "${{ inputs.job }}"}
        run: |
          mkdir w out
          unzip -q "jobs/$JOB.zip" -d w
          rm -rf jobs
          S=$(find w -name 'settings.gradle*' | awk '{print length, $0}' | sort -n | head -1 | cut -d' ' -f2-)
          cd "$(dirname "$S")"
          sudo apt-get update -qq && sudo apt-get install -y -qq clamav >/dev/null
          sudo systemctl stop clamav-freshclam || true
          sudo freshclam --quiet
          clamscan -r --infected . || { echo MALWARE_FOUND; exit 1; }
          if [ -f check_js.py ]; then python3 check_js.py; fi
          if [ -f gradlew ] && [ -f gradle/wrapper/gradle-wrapper.jar ]; then bash gradlew assembleDebug; else gradle assembleDebug; fi
          find . -path '*outputs/apk*' -name '*.apk' -exec cp {} "$GITHUB_WORKSPACE/out/" \\;
          if [ -f gradlew ] && [ -f gradle/wrapper/gradle-wrapper.jar ]; then G="bash gradlew"; else G=gradle; fi
          $G :app:dependencies --configuration debugRuntimeClasspath > "$GITHUB_WORKSPACE/out/dependencies.txt" || true
      - uses: actions/upload-artifact@v6
        with: {name: apk, path: out, if-no-files-found: error, retention-days: 7}
  sign:
    needs: apk
    runs-on: ubuntu-latest
    steps:
      - uses: actions/download-artifact@v7
        with: {name: apk, path: out}
      - env: {KS: "${{ secrets.KEYSTORE_B64 }}", KS_PASS: "${{ secrets.KEYSTORE_PASSWORD }}"}
        run: |
          if [ -n "$KS" ]; then
            echo "$KS" | base64 -d > "$RUNNER_TEMP/ks.p12"
            S=$(ls -d "$ANDROID_HOME"/build-tools/* | sort -V | tail -1)/apksigner
            for f in out/*.apk; do "$S" sign --ks "$RUNNER_TEMP/ks.p12" --ks-type PKCS12 --ks-key-alias app --ks-pass env:KS_PASS "$f"; done
          fi
      - uses: actions/upload-artifact@v6
        with: {name: final, path: out, retention-days: 7}
"""

def make_zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, body in files.items():
            z.writestr(name, body)
    return buf.getvalue()

def read_zip(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        if len(infos) > 2000 or sum(i.file_size for i in infos) > 100_000_000:
            raise ValueError("ZIP অনেক বড়")
        return {i.filename: z.read(i) for i in infos
                if not i.filename.startswith(("/", "__MACOSX/")) and ".." not in i.filename.split("/")}

CHECK_JS = r'''import pathlib, re, subprocess, sys, tempfile
bad = 0
for p in pathlib.Path("app/src/main/assets").rglob("*"):
    if p.suffix not in (".js", ".html"):
        continue
    text = p.read_text(errors="ignore")
    parts = [text] if p.suffix == ".js" else re.findall(r"<script(?![^>]*(?:src|type)=)[^>]*>(.*?)</script>", text, re.S | re.I)
    for code in parts:
        with tempfile.NamedTemporaryFile("w", suffix=".js") as f:
            f.write(code)
            f.flush()
            r = subprocess.run(["node", "--check", f.name], capture_output=True, text=True)
        if r.returncode:
            bad = 1
            print(f"JS error in {p}: {r.stderr[:800]}")
sys.exit(bad)
'''

def android_project(assets, name, pid, version):
    """Wrap a web app (assets must contain index.html) in a WebView Android project."""
    name = "".join(ch for ch in name if ch.isalnum() or ch.isspace() or "\u0980" <= ch <= "\u09ff").strip()[:30] or "My App"
    pkg = f"com.appbuilder.p{pid}"
    files = {
        "check_js.py": CHECK_JS,
        "settings.gradle": "pluginManagement { repositories { google(); mavenCentral(); gradlePluginPortal() } }\n"
                           "dependencyResolutionManagement { repositories { google(); mavenCentral() } }\n"
                           "rootProject.name = 'app'\ninclude ':app'\n",
        "build.gradle": "plugins { id 'com.android.application' version '8.7.3' apply false }\n",
        "app/build.gradle": "plugins { id 'com.android.application' }\n"
            f"android {{ namespace '{pkg}'; compileSdk 35\n  defaultConfig {{ applicationId '{pkg}'; minSdk 24; "
            f"targetSdk 34; versionCode {version}; versionName '1.0.{version - 1}' }} }}\n",
        "app/src/main/AndroidManifest.xml":
            '<manifest xmlns:android="http://schemas.android.com/apk/res/android">\n'
            '<uses-permission android:name="android.permission.INTERNET"/>\n'
            f'<application android:label="{name}">\n'
            '<activity android:name=".MainActivity" android:exported="true" android:configChanges="orientation|screenSize">\n'
            '<intent-filter><action android:name="android.intent.action.MAIN"/>'
            '<category android:name="android.intent.category.LAUNCHER"/></intent-filter>\n'
            '</activity></application></manifest>\n',
        f"app/src/main/java/com/appbuilder/p{pid}/MainActivity.java":
            f"package {pkg};\nimport android.app.Activity;\nimport android.os.Bundle;\nimport android.webkit.*;\n"
            "public class MainActivity extends Activity {\n  @Override protected void onCreate(Bundle b) {\n"
            "    super.onCreate(b);\n    WebView w = new WebView(this);\n"
            "    w.getSettings().setJavaScriptEnabled(true);\n    w.getSettings().setDomStorageEnabled(true);\n"
            "    w.setWebViewClient(new WebViewClient());\n    w.setWebChromeClient(new WebChromeClient());\n"
            '    w.loadUrl("file:///android_asset/index.html");\n    setContentView(w);\n  }\n}\n',
    }
    files.update({f"app/src/main/assets/{k}": v for k, v in assets.items()})
    return make_zip(files)

def find_project(files):
    """('gradle', None), ('web', assets) or (None, None)"""
    if any(n.split("/")[-1].startswith("settings.gradle") for n in files):
        return "gradle", None
    pages = sorted((n for n in files if n.split("/")[-1] == "index.html"), key=len)
    if pages:
        root = pages[0][:-len("index.html")]
        return "web", {n[len(root):]: b for n, b in files.items() if n.startswith(root)}
    return None, None

async def fix_project(source, log, max_tokens):
    files = read_zip(source)
    code = {n: b.decode("utf-8", "ignore") for n, b in files.items()
            if n.endswith((".gradle", ".kts", ".xml", ".java", ".kt", ".properties", ".toml", ".js", ".html", ".css"))}
    listing = "\n".join(f"=== {n}\n{t}" for n, t in code.items() if n.split("/")[-1] in log or "gradle" in n)
    text, used = await ask(
        "Fix this Android build error; write any missing file. Change as little as possible. For each file output "
        "a line '=== path', then its full content, then a line '<<END>>'.",
        f"LOG:\n{log}\n\nALL FILES:\n{chr(10).join(files)}\n\nCONTENT:\n{listing[:40000]}", max_tokens)
    changes = {n.strip(): c for n, c in re.findall(r"^=== (.+?)\n(.*?)\n<<END>>", text, re.S | re.M)
               if not n.startswith("/") and ".." not in n and n.strip() != "check_js.py"}
    if not changes:
        raise RuntimeError("AI কোনো সংশোধন দিতে পারেনি")
    return make_zip({**files, **changes}), used

def configured():
    return bool((vault.get("GitHub") or os.getenv("GITHUB_TOKEN"))
                and (vault.get("repo") or os.getenv("BUILD_REPO")))

def _github():
    token = vault.get("GitHub") or os.getenv("GITHUB_TOKEN")
    repo = vault.get("repo") or os.getenv("BUILD_REPO")
    if not (token and repo):
        raise RuntimeError("Owner Panel > API Keys-এ GitHub token দিন এবং /buildrepo owner/name চালান")
    head = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    return aiohttp.ClientSession(headers=head), f"https://api.github.com/repos/{repo}"

async def _api(s, method, url, **kw):
    async with s.request(method, url, **kw) as r:
        if r.status >= 300:
            raise RuntimeError(f"GitHub HTTP {r.status}")
        kind = r.content_type
        return await r.json() if kind == "application/json" else await r.read()

async def setup_repo():
    s, base = _github()
    async with s:
        url = f"{base}/contents/.github/workflows/build.yml"
        body = {"message": "add build workflow", "content": base64.b64encode(WORKFLOW.encode()).decode()}
        async with s.get(url) as r:
            if r.status == 200:
                body["sha"] = (await r.json())["sha"]
        if not (await _api(s, "GET", base))["private"]:
            raise RuntimeError("Build repository অবশ্যই Private হতে হবে")
        await _api(s, "PUT", url, json=body)

async def build(source):
    """Returns (apk_bytes, None) or (None, error_log)."""
    job = secrets.token_hex(8)
    s, base = _github()
    async with s:
        info = await _api(s, "GET", base)
        if not info["private"]:
            raise RuntimeError("Build repository অবশ্যই Private হতে হবে")
        branch = info["default_branch"]
        url = f"{base}/contents/jobs/{job}.zip"
        put = await _api(s, "PUT", url, json={"message": f"job {job}", "content": base64.b64encode(source).decode()})
        try:
            await _api(s, "POST", f"{base}/actions/workflows/build.yml/dispatches",
                       json={"ref": branch, "inputs": {"job": job}})
            for _ in range(380):
                await asyncio.sleep(10)
                runs = await _api(s, "GET", f"{base}/actions/workflows/build.yml/runs?per_page=30")
                run = next((x for x in runs["workflow_runs"] if x["display_title"] == f"build {job}"), None)
                if run and run["status"] == "completed":
                    break
            else:
                raise RuntimeError("Build timeout")
            if run["conclusion"] == "success":
                arts = await _api(s, "GET", f"{base}/actions/runs/{run['id']}/artifacts")
                final = next(a for a in arts["artifacts"] if a["name"] == "final")
                data = await _api(s, "GET", final["archive_download_url"])
                out = read_zip(data)
                apks = [b for n, b in out.items() if n.endswith(".apk")]
                if apks:
                    return apks[0], out.get("dependencies.txt", b"").decode("utf-8", "ignore") or None
                return None, "APK পাওয়া যায়নি"
            jobs = await _api(s, "GET", f"{base}/actions/runs/{run['id']}/jobs")
            log = await _api(s, "GET", f"{base}/actions/jobs/{next((j for j in jobs["jobs"] if j["conclusion"] == "failure"), jobs["jobs"][0])["id"]}/logs")
            return None, log.decode("utf-8", "ignore")[-8000:]
        finally:
            try:
                await _api(s, "DELETE", url, json={"message": "cleanup", "sha": put["content"]["sha"]})
            except Exception:
                pass  # a failed cleanup must not discard a finished APK
