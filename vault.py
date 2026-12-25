"""API keys set from Telegram, stored encrypted (AES-256-GCM)."""
import os
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import config
from db import q

def put(name, value):
    nonce = os.urandom(12)
    q("INSERT OR REPLACE INTO secrets VALUES(?,?)", name,
      nonce + AESGCM(config.MASTER_KEY).encrypt(nonce, value.encode(), name.encode()))

def get(name):
    row = q("SELECT blob FROM secrets WHERE name=?", name)
    if not row:
        return None
    blob = row[0][0]
    return AESGCM(config.MASTER_KEY).decrypt(blob[:12], blob[12:], name.encode()).decode()

def delete(name):
    q("DELETE FROM secrets WHERE name=?", name)
