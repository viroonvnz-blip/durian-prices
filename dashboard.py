"""Dashboard ราคาทุเรียน (ข้อมูลจาก xiaoju365 durian-daily) — อ่านอย่างเดียว เปิดเฉพาะเครื่องนี้
usage: python dashboard.py [--port=8795] [--no-open] [--auto=N]
  --auto=N   อัปเดตเองทุก N ชั่วโมงขณะเปิดอยู่ (ค่าเริ่มต้น 0 = ปิด เพราะ Task Scheduler "DurianScraper" ทำให้แล้ว)
เปิด http://127.0.0.1:8795 — ปุ่ม "อัปเดตตอนนี้" = รัน update.py (fetch -> fx -> build)
"""
import os, sys, gzip, json, time, threading, subprocess, webbrowser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
PORT = next((int(a.split("=")[1]) for a in sys.argv if a.startswith("--port=")), 8795)
AUTO_H = next((float(a.split("=")[1]) for a in sys.argv if a.startswith("--auto=")), 0.0)
CSV = {"hist_moc.csv", "hist_xinfadi.csv", "hist_vn.csv", "hist_export.csv", "market_prices.csv", "origin_vn.csv", "border_containers.csv", "thai_doa_export.csv", "all_tables.csv", "all_cells.csv", "durian.sqlite"}
_job = {"running": False, "last": "", "log": "", "t": 0}
_lock = threading.Lock()


def update():
    """fetch.py -> build.py ใน process แยก เก็บ log ไว้ให้หน้าเว็บอ่าน"""
    with _lock:
        if _job["running"]:
            return False
        _job.update(running=True, log="", t=time.time())
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    log = []
    ok = True
    for script in ("update.py",):
        r = subprocess.run([sys.executable, os.path.join(HERE, script)], cwd=HERE, env=env,
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        log.append(f"$ python {script}\n{r.stdout[-3000:]}{r.stderr[-2000:]}")
        if r.returncode != 0:
            ok = False
            break
    _job.update(running=False, last=time.strftime("%Y-%m-%d %H:%M") + (" OK" if ok else " FAIL"),
                log="\n".join(log))
    print(f"[update] {_job['last']}")
    return True


def auto_loop():
    while True:
        time.sleep(AUTO_H * 3600)
        update()


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, body, ctype, code=200, extra=()):
        if isinstance(body, str):
            body = body.encode("utf-8")
        gz = "gzip" in (self.headers.get("Accept-Encoding") or "") and len(body) > 2048 and "sqlite" not in ctype
        if gz:
            body = gzip.compress(body, 5)
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if gz:
            self.send_header("Content-Encoding", "gzip")
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p = self.path.split("?")[0]
        if p in ("/", "/index.html"):
            return self._send(open(os.path.join(HERE, "dashboard.html"), "rb").read(), "text/html; charset=utf-8")
        if p in ("/api/data", "/data.json"):
            fn = os.path.join(DATA, "dashboard.json")
            if not os.path.exists(fn):
                return self._send('{"error":"ยังไม่มีข้อมูล กด อัปเดตตอนนี้"}', "application/json", 404)
            return self._send(open(fn, "rb").read(), "application/json; charset=utf-8")
        if p == "/history.json":
            fn = os.path.join(DATA, "history.json")
            if os.path.exists(fn):
                return self._send(open(fn, "rb").read(), "application/json; charset=utf-8")
            return self._send("{}", "application/json", 404)
        if p == "/api/status":
            return self._send(json.dumps(_job, ensure_ascii=False), "application/json; charset=utf-8")
        if p.startswith("/data/") and p[6:] in CSV:
            fn = os.path.join(DATA, p[6:])
            if os.path.exists(fn):
                ct = "application/octet-stream" if fn.endswith(".sqlite") else "text/csv; charset=utf-8"
                return self._send(open(fn, "rb").read(), ct,
                                  extra=[("Content-Disposition", f'attachment; filename="{p[6:]}"')])
        self._send("not found", "text/plain", 404)

    def do_POST(self):
        if self.path == "/api/update":
            started = not _job["running"]
            if started:
                threading.Thread(target=update, daemon=True).start()
            return self._send(json.dumps({"started": started}), "application/json")
        self._send("not found", "text/plain", 404)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if not os.path.exists(os.path.join(DATA, "dashboard.json")):
        update()
    if AUTO_H > 0:
        threading.Thread(target=auto_loop, daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    url = f"http://127.0.0.1:{PORT}"
    print(f"dashboard: {url}  (อัปเดตอัตโนมัติทุก {AUTO_H:g} ชม.)" if AUTO_H > 0 else f"dashboard: {url}")
    if "--no-open" not in sys.argv:
        webbrowser.open(url)
    srv.serve_forever()


if __name__ == "__main__":
    main()
