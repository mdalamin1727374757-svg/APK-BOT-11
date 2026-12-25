import gzip, hashlib, json, logging, os, sqlite3, tempfile
from datetime import datetime, timedelta
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import config
from core import now
from db import con

def index_path():
    return config.BACKUP_DIR / "manifests" / "index_90d.json"

def index():
    p = index_path()
    return json.loads(p.read_text()) if p.exists() else []

def save_index(items):
    p = index_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, indent=1))
    tmp.replace(p)

def create(label="auto"):
    config.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as d:
        copy = sqlite3.connect(f"{d}/s.db")
        con.backup(copy)
        copy.close()
        raw = open(f"{d}/s.db", "rb").read()
    nonce = os.urandom(12)
    blob = nonce + AESGCM(config.MASTER_KEY).encrypt(nonce, gzip.compress(raw), None)
    name = f"{now():%Y%m%d-%H%M%S-%f}-{label}.enc"
    with open(config.BACKUP_DIR / name, "xb") as f:
        f.write(blob)
    items = index() + [{"name": name, "time": now().isoformat(), "pinned": False,
                        "sha256": hashlib.sha256(blob).hexdigest()}]
    cut = now() - timedelta(days=90)
    keep = []
    for n, b in enumerate(items):
        if b["pinned"] or n == len(items) - 1 or datetime.fromisoformat(b["time"]) > cut:
            keep.append(b)
        else:
            (config.BACKUP_DIR / b["name"]).unlink(missing_ok=True)
    save_index(keep)
    bucket = os.getenv("S3_BUCKET")
    if bucket:  # off-site copy (AWS S3, Cloudflare R2, MinIO)
        try:
            import boto3
            s3 = boto3.client("s3", endpoint_url=os.getenv("S3_ENDPOINT") or None)
            s3.upload_file(str(config.BACKUP_DIR / name), bucket, name)
            s3.upload_file(str(index_path()), bucket, "manifests/index_90d.json")
        except Exception:
            logging.exception("S3 upload failed")
    return name

def pin(name):
    items = index()
    found = [b for b in items if b["name"] == name]
    for b in found:
        b["pinned"] = True
    save_index(items)
    return bool(found)

def restore(name, apply=False):
    """Merge/upsert restore. The audit log is never overwritten."""
    meta = next((b for b in index() if b["name"] == name), None)
    if not meta:
        raise ValueError("backup পাওয়া যায়নি")
    blob = (config.BACKUP_DIR / name).read_bytes()
    if hashlib.sha256(blob).hexdigest() != meta["sha256"]:
        raise ValueError("checksum মেলেনি")
    raw = gzip.decompress(AESGCM(config.MASTER_KEY).decrypt(blob[:12], blob[12:], None))
    if apply:
        create("pre_restore")
    with tempfile.TemporaryDirectory() as d:
        open(f"{d}/r.db", "wb").write(raw)
        con.execute("ATTACH ? AS old", (f"{d}/r.db",))
        try:
            report = {}
            have = {x[0] for x in con.execute("SELECT name FROM old.sqlite_master WHERE type='table'")}
            for t in [t for t in ("users", "perms", "chats", "secrets", "projects", "settings", "buttons", "prefs") if t in have]:
                report[t] = con.execute(f"SELECT COUNT(*) FROM old.{t}").fetchone()[0]
                if apply:
                    con.execute(f"INSERT OR REPLACE INTO main.{t} SELECT * FROM old.{t}")
        finally:
            con.execute("DETACH old")
    return report
