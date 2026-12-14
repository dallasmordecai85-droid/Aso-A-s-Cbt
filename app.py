"""CBT Exam System - start here: python app.py

Runs on one PC; students connect from their browsers over the local network
(no internet needed). Each component lives in its own file:

  database.py      Component 1  database tables
  upload.py        Component 2  question upload + question bank
  exam_engine.py   Component 3  create exams, shuffle questions/options
  student_exam.py  Component 4  student exam pages, saving answers, results
  marking.py       Component 5  marking
  results.py       Component 6  score filtering and Excel export
  theory.py        Component 7  marking of theory answers by the teacher
  exams.py         exam list, archive and delete
  subjects.py      the admin adds, renames and removes subjects
  teachers.py      the admin creates teacher accounts and chooses their subjects
"""
import os
import socket
import sys
import threading
import webbrowser

from flask import Flask, render_template

import analytics
import auth
import backup
import exam_engine
import exams
import results
import student_exam
import students
import subjects
import teacher
import teachers
import theory
import upload
import notes
from database import init_db
from paths import FROZEN, RESOURCE_DIR, secret_key
from utils import local_ip

app = Flask(__name__,
            template_folder=os.path.join(RESOURCE_DIR, "templates"),
            static_folder=os.path.join(RESOURCE_DIR, "static"))
app.secret_key = secret_key()
app.config.update(SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_HTTPONLY=True)
# Create tables on startup (Render / gunicorn does not call main())
try:
    init_db()
except Exception as e:
    print(f"init_db failed: {e}")

for module in (auth, teacher, upload, students, exam_engine, student_exam, results, exams, theory, subjects, teachers, analytics, notes):
    app.register_blueprint(module.bp)


@app.errorhandler(403)
def forbidden(error):
    return render_template("forbidden.html"), 403


def port_in_use(port):
    s = socket.socket()
    s.settimeout(0.5)
    try:
        return s.connect_ex(("127.0.0.1", port)) == 0
    finally:
        s.close()


def main():
    port = int(os.environ.get("CBT_PORT", "5000"))
    url = f"http://127.0.0.1:{port}"
    open_browser = FROZEN or bool(os.environ.get("CBT_OPEN_BROWSER"))
    if port_in_use(port):
        print(f"\n  The CBT portal is already running on this computer: {url}")
        if open_browser:
            webbrowser.open(url)
        return
    init_db()
    backup.start_auto_backup()
    print("\n  CBT Exam System is running (no internet needed)")
    print(f"  On this PC:        {url}")
    print(f"  Students open:     http://{local_ip()}:{port}")
    print("  Teacher login:     admin / admin123  (change it after logging in)")
    print("  Keep this window open while students write. Close it to stop the portal.\n")
    if open_browser:
        threading.Timer(1.5, webbrowser.open, args=(url,)).start()
    try:
        from waitress import serve            # a proper server for a whole class at once
    except ImportError:
        app.run(host="0.0.0.0", port=port, debug=False, threaded=True)
    else:
        serve(app, host="0.0.0.0", port=port, threads=16)


if __name__ == "__main__":
    try:
        main()
    except Exception:                          # keep the window open so the message can be read
        import traceback
        traceback.print_exc()
        if FROZEN:
            try:
                input("\nThe portal could not start. Press Enter to close this window...")
            except EOFError:
                pass
        raise
