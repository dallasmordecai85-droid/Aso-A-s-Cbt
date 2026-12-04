"""Where the program's files and the data live.
Works the same from PyCharm and as a packaged app (the .exe made by PyInstaller)."""
import os
import secrets
import sys

FROZEN = bool(getattr(sys, "frozen", False))          # True inside the packaged app

if FROZEN:
    APP_DIR = os.path.dirname(sys.executable)          # the folder holding CBT_Portal.exe
    RESOURCE_DIR = getattr(sys, "_MEIPASS", APP_DIR)   # where the pages and pictures were packed
else:
    APP_DIR = RESOURCE_DIR = os.path.dirname(os.path.abspath(__file__))


def _data_dir():
    """Your data (database, backups, login key) is kept apart from the program files, so the
    program can be replaced by a newer one without touching it."""
    custom = os.environ.get("CBT_DATA_DIR")
    if custom:
        path = custom
    elif FROZEN:
        path = os.path.join(APP_DIR, "data")
    else:
        path = APP_DIR                                  # PyCharm: cbt.db stays in the project folder
    os.makedirs(path, exist_ok=True)
    return path


DATA_DIR = _data_dir()
BACKUP_DIR = os.path.join(DATA_DIR, "backups")


def secret_key():
    """The private key that protects login cookies: random for each installation, created once and
    kept in the data folder. (A key written in the code would let anyone on the network pretend to
    be the administrator.)"""
    env = os.environ.get("CBT_SECRET")
    if env:
        return env
    path = os.path.join(DATA_DIR, "secret.key")
    try:
        with open(path, encoding="utf-8") as f:
            key = f.read().strip()
        if key:
            return key
    except OSError:
        pass
    key = secrets.token_hex(32)
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(key)
    except OSError:
        pass
    return key
