"""Database layer: Supabase PostgreSQL in hosted deployments; SQLite only on desktop."""
import os, re, sqlite3
from werkzeug.security import generate_password_hash
from paths import DATA_DIR

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
# Render must never silently fall back to a local SQLite file. The explicit flag
# also makes this rule apply to other hosted deployments using the same project.
IS_RENDER = os.environ.get("RENDER", "").strip().lower() in {"1", "true", "yes"}
REQUIRE_SUPABASE = (
    IS_RENDER
    or os.environ.get("ASO_REQUIRE_SUPABASE", "").strip().lower() in {"1", "true", "yes"}
)
if REQUIRE_SUPABASE and not DATABASE_URL:
    raise RuntimeError(
        "Supabase is required for this hosted deployment, but DATABASE_URL is missing. "
        "Set DATABASE_URL in the Render environment variables to your Supabase PostgreSQL connection string."
    )
if DATABASE_URL and not DATABASE_URL.lower().startswith(("postgres://", "postgresql://")):
    raise RuntimeError("DATABASE_URL must be a PostgreSQL connection string from Supabase.")
USE_POSTGRES = bool(DATABASE_URL)
DB_NAME = DATABASE_URL if USE_POSTGRES else os.path.join(DATA_DIR, "cbt.db")
SUBJECTS = ["Chemistry", "Physics", "Mathematics", "Biology"]

class HybridRow(dict):
    def __getitem__(self, key):
        if isinstance(key, int):
            return list(self.values())[key]
        return super().__getitem__(key)

class PGCursor:
    def __init__(self, cursor, lastrowid=None): self._c, self.lastrowid = cursor, lastrowid
    @property
    def rowcount(self): return self._c.rowcount
    def _row(self, r): return HybridRow(r) if r is not None and isinstance(r, dict) else r
    def fetchone(self): return self._row(self._c.fetchone())
    def fetchall(self): return [self._row(r) for r in self._c.fetchall()]
    def __iter__(self):
        for r in self._c: yield self._row(r)

class PGConnection:
    def __init__(self, raw): self.raw = raw
    def _sql(self, sql):
        sql = sql.replace("INSERT OR IGNORE INTO", "INSERT INTO")
        sql = sql.replace("?", "%s")
        sql = re.sub(r"GROUP_CONCAT\(([^,]+),\s*'([^']*)'\)", r"STRING_AGG(\1, '\2')", sql, flags=re.I)
        sql = re.sub(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*=\s*%s\s+COLLATE\s+NOCASE", r"LOWER(\1) = LOWER(%s)", sql, flags=re.I)
        sql = re.sub(r"ORDER BY\s+([A-Za-z_][A-Za-z0-9_.]*)\s+COLLATE\s+NOCASE", r"ORDER BY LOWER(\1)", sql, flags=re.I)
        return sql
    def execute(self, sql, params=()):
        original = sql
        if re.match(r"\s*PRAGMA\s+table_info\(", original, re.I):
            table = re.search(r"table_info\((\w+)\)", original, re.I).group(1)
            cur = self.raw.execute("SELECT column_name AS name FROM information_schema.columns WHERE table_schema=current_schema() AND table_name=%s ORDER BY ordinal_position", (table,))
            return PGCursor(cur)
        sql = self._sql(sql)
        ignore = bool(re.search(r"INSERT OR IGNORE", original, re.I))
        if ignore and "ON CONFLICT" not in sql.upper(): sql += " ON CONFLICT DO NOTHING"
        wants_id = bool(re.match(r"\s*INSERT\s+INTO\s+(users|subjects|student_notes|questions|exams|attempts|analytics_interventions|answers)\b", sql, re.I)) and "ON CONFLICT" not in sql.upper() and "RETURNING" not in sql.upper()
        if wants_id: sql += " RETURNING id"
        cur = self.raw.execute(sql, params)
        last_id = None
        if wants_id:
            row = cur.fetchone()
            if row: last_id = row["id"]
        return PGCursor(cur, last_id)
    def executemany(self, sql, seq): return PGCursor(self.raw.executemany(self._sql(sql), seq))
    def executescript(self, script):
        if USE_POSTGRES:
            script = re.sub(r"INTEGER\s+PRIMARY\s+KEY\s+AUTOINCREMENT", "SERIAL PRIMARY KEY", script, flags=re.I)
        statements = [part.strip() for part in script.split(';') if part.strip()]
        if USE_POSTGRES:
            # PostgreSQL requires referenced tables to exist before their foreign keys are declared.
            statements.sort(key=lambda part: 0 if re.search(r"CREATE TABLE IF NOT EXISTS subjects\s*\(", part, re.I) else 1)
        for statement in statements: self.execute(statement)
    def commit(self): self.raw.commit()
    def rollback(self): self.raw.rollback()
    def close(self): self.raw.close()


def get_db():
    # Defense in depth: even if environment variables change after import, a
    # hosted instance is never permitted to open or create a local SQLite DB.
    if REQUIRE_SUPABASE and not USE_POSTGRES:
        raise RuntimeError("Hosted ASO deployments must use Supabase PostgreSQL; SQLite fallback is disabled.")
    if USE_POSTGRES:
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as exc:
            raise RuntimeError("PostgreSQL driver missing. Install psycopg[binary].") from exc
        return PGConnection(psycopg.connect(DATABASE_URL, row_factory=dict_row, connect_timeout=15, sslmode="require", prepare_threshold=None))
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
    # Keep the local desktop database schema upgrade path intact.
    new_columns = {
        "student_notes": [("attachment_path", "TEXT DEFAULT ''"), ("attachment_name", "TEXT DEFAULT ''")],
        "users": [("class_name", "TEXT DEFAULT ''"), ("is_admin", "INTEGER DEFAULT 0"), ("photo_path", "TEXT DEFAULT ''")],
        "questions": [("class_name", "TEXT DEFAULT ''"), ("qtype", "TEXT DEFAULT 'objective'"), ("marks", "INTEGER DEFAULT 1"), ("guide", "TEXT DEFAULT ''"), ("topic", "TEXT DEFAULT ''"), ("cognitive_tag", "TEXT DEFAULT ''")],
        "exams": [("class_name", "TEXT DEFAULT ''"), ("num_theory", "INTEGER DEFAULT 0"), ("obj_marks", "INTEGER DEFAULT 1"), ("archived", "INTEGER DEFAULT 0")],
        "attempts": [("theory_score", "REAL"), ("theory_max", "REAL DEFAULT 0"), ("theory_marked", "INTEGER DEFAULT 1"), ("marked_by", "INTEGER"), ("marked_at", "TEXT"), ("result_published", "INTEGER DEFAULT 0")],
        "answers": [("text_answer", "TEXT"), ("awarded", "REAL"), ("seconds_spent", "REAL")],
    }
    if USE_POSTGRES:
        for table, columns in new_columns.items():
            have = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
            for name, ddl in columns:
                if name not in have:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")
    else:
        for table, columns in new_columns.items():
            have = [r["name"] for r in conn.execute(f"PRAGMA table_info({table})")]
            for name, ddl in columns:
                if name not in have: conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")

    if conn.execute("SELECT COUNT(*) FROM subjects").fetchone()[0] == 0:
        for subject in SUBJECTS:
            if USE_POSTGRES:
                conn.execute("INSERT INTO subjects(name) VALUES (?) ON CONFLICT(name) DO NOTHING", (subject,))
            else: conn.execute("INSERT INTO subjects(name) VALUES (?)", (subject,))
    if not conn.execute("SELECT 1 FROM users WHERE is_admin = 1").fetchone():
        conn.execute("UPDATE users SET is_admin = 1 WHERE id = (SELECT MIN(id) FROM users WHERE role='teacher')")
    has_teacher = conn.execute("SELECT 1 FROM users WHERE role='teacher' LIMIT 1").fetchone()
    if not has_teacher:
        conn.execute("INSERT INTO users(username, password, full_name, role, is_admin) VALUES (?,?,?,?,1)",
                      ("admin", generate_password_hash("admin123"), "Administrator", "teacher"))
    conn.commit(); conn.close()

if __name__ == "__main__":
    init_db()
    print("Database ready:", "Supabase PostgreSQL" if USE_POSTGRES else DB_NAME)
