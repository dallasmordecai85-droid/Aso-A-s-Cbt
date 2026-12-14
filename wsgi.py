"""Production WSGI entry point for Render/Gunicorn."""
import os
from werkzeug.middleware.proxy_fix import ProxyFix
from app import app
from database import init_db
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
# Initialize persistent storage before serving requests.
init_db()
if os.environ.get("CBT_DISABLE_AUTO_BACKUP", "0") != "1":
    backup.start_auto_backup()

@app.get("/healthz")
def healthz():
    return {"status": "ok"}, 200
