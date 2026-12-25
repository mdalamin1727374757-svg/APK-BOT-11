import io, re, stat, zipfile

SECRETS = {"private key": rb"-----BEGIN [A-Z ]*PRIVATE KEY", "AWS key": rb"AKIA[0-9A-Z]{16}",
           "bot token": rb"\b\d{8,10}:[A-Za-z0-9_-]{35}\b", "API key": rb"\bsk-[A-Za-z0-9_-]{20,}"}
MAX_FILES, MAX_FILE, MAX_TOTAL = 2000, 10_000_000, 100_000_000

def scan(data):
    rep = {"files": 0, "read": 0, "skipped": [], "warnings": [], "apk_ready": False}
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        rep["files"] = len(infos)
        if len(infos) > MAX_FILES or sum(i.file_size for i in infos) > MAX_TOTAL:
            rep["warnings"].append("ZIP অনেক বড় (সম্ভাব্য zip bomb), খোলা হয়নি")
            return rep
        for i in infos:
            name = i.filename
            if name.startswith("/") or ".." in name.split("/") or stat.S_ISLNK(i.external_attr >> 16):
                rep["skipped"].append([name, "unsafe path/link"])
                continue
            if i.file_size > MAX_FILE:
                rep["skipped"].append([name, "too large"])
                continue
            try:
                body = z.read(i)
            except Exception as e:
                rep["skipped"].append([name, type(e).__name__])
                continue
            rep["read"] += 1
            rep["warnings"] += [f"{name}: {k}" for k, p in SECRETS.items() if re.search(p, body)]
    return rep
