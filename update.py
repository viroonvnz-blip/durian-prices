"""รอบอัปเดตเดียว: fetch.py -> fx.py -> build.py (ล็อกกันรันซ้อนระหว่าง Task Scheduler กับปุ่มใน dashboard)
usage: python update.py
"""
import os, sys, time, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
LOCK = os.path.join(HERE, "update.lock")
STALE = 30 * 60   # ล็อกค้างเกิน 30 นาที = รอบก่อนตาย ลบทิ้งได้


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if os.path.exists(LOCK) and time.time() - os.path.getmtime(LOCK) > STALE:
        os.remove(LOCK)
    try:
        fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        print("มีรอบอัปเดตอื่นกำลังรันอยู่ ข้าม")
        return 0
    try:
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        print(f"==== {time.strftime('%Y-%m-%d %H:%M:%S')} update", flush=True)
        # history.py ไม่ทำให้รอบพัง (แหล่งไหนล่มข้ามไป) · MOC จำกัดเวลา 8 นาที/รอบ ที่เหลือทำต่อรอบหน้า
        for s in ("fetch.py", "fx.py", "history.py", "build.py", "build_hist.py"):
            r = subprocess.run([sys.executable, "-u", os.path.join(HERE, s)], cwd=HERE, env=env)
            if r.returncode != 0:
                print(f"{s} FAIL exit {r.returncode}", flush=True)
                return r.returncode
        print(f"==== {time.strftime('%Y-%m-%d %H:%M:%S')} OK")
        return 0
    finally:
        os.remove(LOCK)


if __name__ == "__main__":
    sys.exit(main())
