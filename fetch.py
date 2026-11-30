"""ดึงหน้า durian-daily ทุกวันจาก sitemap เก็บ HTML ดิบไว้ใน raw/ (ดึงเฉพาะวันที่ยังไม่มี + 2 วันล่าสุด เขียนทับเมื่อเนื้อหาเปลี่ยน)
usage: python fetch.py [--force]
  --force   ดึงใหม่ทุกวัน (ปกติข้ามไฟล์ที่มีแล้ว ยกเว้น 2 วันล่าสุดที่อาจถูกแก้)
"""
import os, re, sys, time, urllib.request
from parse import parse

BASE = "https://www.xiaoju365.net"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"
HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "raw")
DELAY = 1.0


def get(path):
    r = urllib.request.Request(BASE + path, headers={"User-Agent": UA})
    with urllib.request.urlopen(r, timeout=30) as x:
        return x.read().decode("utf-8")


def dates():
    sm = get("/durian-daily.php?sitemap=1")
    return sorted(set(re.findall(r"date=(\d{4}-\d{2}-\d{2})", sm)))


def main():
    os.makedirs(RAW, exist_ok=True)
    force = "--force" in sys.argv
    ds = dates()
    print(f"sitemap: {len(ds)} วัน {ds[0]} → {ds[-1]}")
    recent = set(ds[-2:])
    got = skip = fail = same = 0
    for d in ds:
        fn = os.path.join(RAW, f"{d}.html")
        if os.path.exists(fn) and not force and d not in recent:
            skip += 1
            continue
        try:
            h = get(f"/durian-daily.php?view=all&date={d}")
        except Exception as e:
            print(f"  {d} FAIL {e}")
            fail += 1
            continue
        time.sleep(DELAY)
        # หน้าที่มีอยู่แล้ว: เขียนทับเฉพาะเมื่อเนื้อหาตาราง/ราคาเปลี่ยน (กัน commit ใน git ทุกรอบเพราะส่วนอื่นของหน้าเปลี่ยน)
        if os.path.exists(fn) and parse(open(fn, encoding="utf-8").read()) == parse(h):
            same += 1
            continue
        with open(fn, "w", encoding="utf-8") as f:
            f.write(h)
        got += 1
        print(f"  {d} {len(h):,} bytes")
    print(f"ดึงใหม่/เปลี่ยน {got} · เหมือนเดิม {same} · ข้าม {skip} · พลาด {fail} · "
          f"รวมไฟล์ {len([f for f in os.listdir(RAW) if f.endswith('.html')])}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
