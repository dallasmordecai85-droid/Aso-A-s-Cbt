"""Component 1: Database (SQLite, stored locally in cbt.db)."""
import os
import sqlite3
from werkzeug.security import generate_password_hash

from paths import DATA_DIR

DB_NAME = os.path.join(DATA_DIR, "cbt.db")

SUBJECTS = ["Chemistry", "Physics", "Mathematics", "Biology"]


def get_db():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = get_db()
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL,
        full_name TEXT,
        class_name TEXT DEFAULT '',
        role TEXT NOT NULL CHECK(role IN ('teacher','student'))
    );

    CREATE TABLE IF NOT EXISTS student_notes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        body TEXT NOT NULL,
        class_name TEXT DEFAULT '',
        subject_id INTEGER,
        published INTEGER DEFAULT 1,
        author_id INTEGER NOT NULL,
        created_at TEXT NOT NULL,
        FOREIGN KEY(subject_id) REFERENCES subjects(id),
        FOREIGN KEY(author_id) REFERENCES users(id)
    );

    CREATE TABLE IF NOT EXISTS subjects (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT UNIQUE NOT NULL
    );

    CREATE TABLE IF NOT EXISTS questions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        subject_id INTEGER NOT NULL,
        question TEXT NOT NULL,
        option_a TEXT, option_b TEXT, option_c TEXT, option_d TEXT,
        correct TEXT NOT NULL CHECK(correct IN ('A','B','C','D')),
        class_name TEXT DEFAULT '',
        qtype TEXT DEFAULT 'objective',   -- 'objective' (A-D) or 'theory' (typed answer, marked by the teacher)
        marks INTEGER DEFAULT 1,          -- marks for a theory question
        guide TEXT DEFAULT '',            -- marking guide for a theory question
        topic TEXT DEFAULT '',            -- optional topic, used by the analytics
        cognitive_tag TEXT DEFAULT '', -- Bloom-style cognitive skill tag
        FOREIGN KEY (subject_id) REFERENCES subjects(id)
    );

    CREATE TABLE IF NOT EXISTS exams (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        subject_id INTEGER NOT NULL,
        title TEXT,
        duration_minutes INTEGER DEFAULT 30,
        num_questions INTEGER DEFAULT 20,
        is_active INTEGER DEFAULT 1,
        class_name TEXT DEFAULT '',
        num_theory INTEGER DEFAULT 0,     -- theory questions per student (0 = objective only)
        obj_marks INTEGER DEFAULT 1,      -- marks for each objective question
        archived INTEGER DEFAULT 0,       -- hidden from the lists, results are kept
        FOREIGN KEY (subject_id) REFERENCES subjects(id)
    );

    CREATE TABLE IF NOT EXISTS attempts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        exam_id INTEGER NOT NULL,
        question_order TEXT,
        started_at TEXT,
        submitted_at TEXT,
        score INTEGER,
        total INTEGER,
        theory_score REAL,
        theory_max REAL DEFAULT 0,
        theory_marked INTEGER DEFAULT 1,
        UNIQUE(user_id, exam_id),
        FOREIGN KEY (user_id) REFERENCES users(id),
        FOREIGN KEY (exam_id) REFERENCES exams(id)
    );

    CREATE TABLE IF NOT EXISTS teacher_subjects (
        user_id INTEGER NOT NULL,
        subject_id INTEGER NOT NULL,
        PRIMARY KEY (user_id, subject_id),
        FOREIGN KEY (user_id) REFERENCES users(id),
        FOREIGN KEY (subject_id) REFERENCES subjects(id)
    );

    CREATE TABLE IF NOT EXISTS exam_questions (
        exam_id INTEGER NOT NULL,
        question_id INTEGER NOT NULL,
        PRIMARY KEY (exam_id, question_id),
        FOREIGN KEY (exam_id) REFERENCES exams(id),
        FOREIGN KEY (question_id) REFERENCES questions(id)
    );

    CREATE TABLE IF NOT EXISTS analytics_interventions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id INTEGER NOT NULL,
        subject_id INTEGER NOT NULL,
        topic TEXT NOT NULL DEFAULT '',
        action TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'Planned',
        created_at TEXT NOT NULL,
        review_date TEXT DEFAULT '',
        outcome TEXT DEFAULT '',
        teacher_id INTEGER NOT NULL,
        FOREIGN KEY(student_id) REFERENCES users(id),
        FOREIGN KEY(subject_id) REFERENCES subjects(id),
        FOREIGN KEY(teacher_id) REFERENCES users(id)
    );

    CREATE TABLE IF NOT EXISTS answers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        attempt_id INTEGER NOT NULL,
        question_id INTEGER NOT NULL,
        chosen TEXT,
        text_answer TEXT,
        awarded REAL,
        seconds_spent REAL,
        UNIQUE(attempt_id, question_id),
        FOREIGN KEY (attempt_id) REFERENCES attempts(id),
        FOREIGN KEY (question_id) REFERENCES questions(id)
    );
    """)

    # older cbt.db files: add new columns without losing any data
    new_columns = {
        "student_notes": [("attachment_path", "TEXT DEFAULT ''"), ("attachment_name", "TEXT DEFAULT ''" )],
        "users": [("class_name", "TEXT DEFAULT ''"), ("is_admin", "INTEGER DEFAULT 0"), ("photo_path", "TEXT DEFAULT ''")],
        "questions": [("class_name", "TEXT DEFAULT ''"), ("qtype", "TEXT DEFAULT 'objective'"),
                      ("marks", "INTEGER DEFAULT 1"), ("guide", "TEXT DEFAULT ''"),
                      ("topic", "TEXT DEFAULT ''"), ("cognitive_tag", "TEXT DEFAULT ''")],
        "exams": [("class_name", "TEXT DEFAULT ''"), ("num_theory", "INTEGER DEFAULT 0"),
                  ("obj_marks", "INTEGER DEFAULT 1"), ("archived", "INTEGER DEFAULT 0")],
        "attempts": [("theory_score", "REAL"), ("theory_max", "REAL DEFAULT 0"),
                     ("theory_marked", "INTEGER DEFAULT 1"), ("marked_by", "INTEGER"), ("marked_at", "TEXT"), ("result_published", "INTEGER DEFAULT 0")],
        "answers": [("text_answer", "TEXT"), ("awarded", "REAL"), ("seconds_spent", "REAL")],
    }
    for table, columns in new_columns.items():
        have = [r["name"] for r in conn.execute(f"PRAGMA table_info({table})")]
        for name, ddl in columns:
            if name not in have:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")

    if conn.execute("SELECT COUNT(*) FROM subjects").fetchone()[0] == 0:     # first run only
        for s in SUBJECTS:
            conn.execute("INSERT INTO subjects(name) VALUES (?)", (s,))

    # older databases: the first teacher account becomes the administrator
    if not conn.execute("SELECT 1 FROM users WHERE is_admin = 1").fetchone():
        conn.execute("""UPDATE users SET is_admin = 1 WHERE id = (SELECT MIN(id) FROM users WHERE role='teacher')""")

    # Default administrator account (change the password after first login)
    has_teacher = conn.execute(
        "SELECT 1 FROM users WHERE role='teacher' LIMIT 1").fetchone()
    if not has_teacher:
        conn.execute(
            "INSERT INTO users(username, password, full_name, role, is_admin) VALUES (?,?,?,?,1)",
            ("admin", generate_password_hash("admin123"), "Administrator", "teacher"))

    conn.commit()
    conn.close()


if __name__ == "__main__":
    init_db()
    print("Database ready:", DB_NAME)
