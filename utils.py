"""Small helpers shared by all components."""
import re
import socket
from datetime import datetime
from functools import wraps

import pandas as pd
from flask import abort, redirect, session, url_for

from database import get_db

FMT = "%Y-%m-%d %H:%M:%S"


def now():
    return datetime.now()


def now_str():
    return now().strftime(FMT)


def login_required(role=None):
    """Protect a page.
    role='student'  -> students only
    role='teacher'  -> any staff member (the administrator or a subject teacher)
    role='admin'    -> only the administrator"""
    def deco(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            if "user_id" not in session:
                return redirect(url_for("auth.login"))
            if role in ("teacher", "admin"):
                conn = get_db()          # checked on every page, so a removed teacher is locked out at once
                who = conn.execute("SELECT is_admin FROM users WHERE id=? AND role='teacher'",
                                   (session["user_id"],)).fetchone()
                conn.close()
                if not who:
                    session.clear()
                    return redirect(url_for("auth.login"))
                session["is_admin"] = bool(who["is_admin"])
                if role == "admin" and not who["is_admin"]:
                    abort(403)
            elif role and session.get("role") != role:
                abort(403)
            return f(*args, **kwargs)
        return wrapper
    return deco


def teacher_subjects(conn):
    """None for the administrator (all subjects); otherwise the ids of the subjects this teacher may mark."""
    if session.get("is_admin"):
        return None
    return [r[0] for r in conn.execute("SELECT subject_id FROM teacher_subjects WHERE user_id=?",
                                       (session["user_id"],))]


def class_where(value, column="class_name"):
    """SQL piece (and arguments) for a class filter. 'SS3' = that class, 'JSS*' = all junior, 'SS*' = all senior."""
    value = clean_class(value)
    if value in ("JSS*", "SS*"):
        return f" AND {column} LIKE ?", [value[:-1] + "%"]
    if value:
        return f" AND {column} = ?", [value]
    return "", []


def read_table(file):
    """Read an uploaded .csv or .xlsx file into a pandas table."""
    name = file.filename.lower()
    if name.endswith(".csv"):
        return pd.read_csv(file, dtype=str, encoding="utf-8-sig").fillna("")
    if name.endswith((".xlsx", ".xls")):
        return pd.read_excel(file, dtype=str).fillna("")
    raise ValueError("Upload a .csv or .xlsx file.")


def local_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except Exception:
        try:
            return socket.gethostbyname(socket.gethostname())
        except Exception:
            return "127.0.0.1"
    finally:
        s.close()


def clean_class(value):
    """'ss 3', 'Ss3' and 'SS3' all become 'SS3'."""
    return re.sub(r"\s+", "", str(value or "")).upper()


def normalize_type(value):
    """'theory' / 'essay' -> 'theory'. Anything else (or empty) -> 'objective'."""
    v = str(value or "").strip().lower()
    return "theory" if v.startswith(("t", "e")) else "objective"


def clean_subject(value):
    """Tidy a subject name typed by a person: one space between words, at most 60 characters.
    'physics' -> 'Physics', 'CIVIC EDUCATION' -> 'Civic Education'; 'Further Mathematics' and 'CRS/IRS' are kept."""
    name = re.sub(r"\s+", " ", str(value or "")).strip()[:60]
    long_word = any(len(w) > 4 for w in re.findall(r"[A-Za-z]+", name))
    if name.islower() or (name.isupper() and long_word):     # keep short capitals such as CRS/IRS or ICT
        name = name.title()
    return name


def find_subject(conn, name):
    """The existing subject with this name, ignoring capital letters (or None)."""
    return conn.execute("SELECT * FROM subjects WHERE name = ? COLLATE NOCASE", (name,)).fetchone()


def get_or_create_subject(conn, name):
    """Id of the subject called `name`; creates it when it does not exist yet."""
    name = clean_subject(name)
    row = find_subject(conn, name)
    if row:
        return row["id"]
    return conn.execute("INSERT INTO subjects(name) VALUES (?)", (name,)).lastrowid
