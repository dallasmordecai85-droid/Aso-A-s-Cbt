"""Native Windows desktop launcher for the CBT portal."""
import os, socket, threading, time
from app import app
from database import init_db
from backup import start_auto_backup
from utils import local_ip
from waitress import serve

PORT = int(os.environ.get("CBT_PORT", "5000"))
URL = f"http://127.0.0.1:{PORT}"

def port_busy(port):
    s=socket.socket(); s.settimeout(.35)
    try: return s.connect_ex(("127.0.0.1",port)) == 0
    finally: s.close()

def server_thread():
    serve(app, host="0.0.0.0", port=PORT, threads=16)

def main():
    import webview
    if port_busy(PORT):
        raise RuntimeError(f"Port {PORT} is already in use. Close the other CBT Portal instance first.")
    init_db()
    start_auto_backup()
    threading.Thread(target=server_thread, daemon=True, name="cbt-web-server").start()
    for _ in range(40):
        if port_busy(PORT): break
        time.sleep(.25)
    window=webview.create_window("CBT Exam Portal", URL, width=1280, height=850, min_size=(920,650))
    webview.start(debug=False)

if __name__ == "__main__":
    main()
