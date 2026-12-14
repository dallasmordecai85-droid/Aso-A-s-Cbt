"""Automatic and on-demand backups of the database (cbt.db)."""
import os
import sqlite3
import threading
import time
from datetime import datetime

import database
from paths import BACKUP_DIR

KEEP = 30                 # how many automatic backups are kept


def make_backup(dest_dir=None, keep=KEEP):
    """Write a consistent copy of the database into dest_dir (default: the backups folder)."""
    if getattr(database, "USE_POSTGRES", False):
        # Supabase PostgreSQL is the source of truth; SQLite file-copy backups do not apply.
        return None
    dest_dir = dest_dir or BACKUP_DIR
    if not os.path.exists(database.DB_NAME):
        return None
    os.makedirs(dest_dir, exist_ok=True)
    path = os.path.join(dest_dir, f"cbt_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db")
    src, dst = sqlite3.connect(database.DB_NAME), sqlite3.connect(path)
    try:
        src.backup(dst)           # safe even while students are writing
    finally:
        dst.close()
        src.close()
    files = sorted(f for f in os.listdir(dest_dir) if f.startswith("cbt_") and f.endswith(".db"))
    for old in files[:-keep]:
        try:
            os.remove(os.path.join(dest_dir, old))
        except OSError:
            pass
    return path


def backup_if_due(min_minutes=30):
    """Back up now unless a backup was made in the last few minutes."""
    try:
        if os.path.isdir(BACKUP_DIR):
            newest = max((os.path.getmtime(os.path.join(BACKUP_DIR, f)) for f in os.listdir(BACKUP_DIR)),
                         default=0)
            if time.time() - newest < min_minutes * 60:
                return None
        return make_backup()
    except Exception as e:                      # a failed backup must never stop the portal
        print("  (backup skipped:", e, ")")
        return None


def start_auto_backup(hours=6):
    """Back up at start-up and then every few hours while the portal runs."""
    backup_if_due()

    def loop():
        while True:
            time.sleep(hours * 3600)
            try:
                make_backup()
            except Exception as e:
                print("  (backup skipped:", e, ")")

    threading.Thread(target=loop, daemon=True).start()
