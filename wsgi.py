"""Production WSGI entry point for Render/Gunicorn."""
import os
from werkzeug.middleware.proxy_fix import ProxyFix
from app import app
from database import init_db, USE_POSTGRES
import backup

# Render terminates HTTPS at its proxy. Trust the forwarded host/protocol headers.
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
app.config.update(
    SESSION_COOKIE_SECURE=True,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    MAX_CONTENT_LENGTH=20 * 1024 * 1024,
)

# Gunicorn imports this module instead of executing app.py as a script.
# Hosted deployments must be connected to Supabase before serving requests.
if os.environ.get("RENDER", "").strip().lower() in {"1", "true", "yes"} and not USE_POSTGRES:
    raise RuntimeError("Render deployment requires Supabase PostgreSQL. Set DATABASE_URL in Render.")
init_db()
if os.environ.get("CBT_DISABLE_AUTO_BACKUP", "1") != "1" and not USE_POSTGRES:
    backup.start_auto_backup()

@app.get("/healthz")
def healthz():
    # Include a real database ping so Render does not report a healthy app
    # when its Supabase connection is misconfigured or unavailable.
    from database import get_db
    conn = get_db()
    try:
        conn.execute("SELECT 1").fetchone()
    finally:
        conn.close()
    return {"status": "ok", "database": "supabase_postgresql" if USE_POSTGRES else "local_sqlite"}, 200
