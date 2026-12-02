"""ข้อมูลย้อนหลังหลายปี -> raw/hist/ (ดึงเฉพาะส่วนที่ยังไม่มี · แหล่งไหนล่มข้ามไป ไม่ทำให้รอบอัปเดตพัง)
  moc/{id}_{ปี}Q{1-4}.json  ราคาขายส่งไทยรายวัน (กรมการค้าภายใน dataapi.moc.go.th) 2012 → (ไฟล์ละไตรมาส)
                            ยิงทีละ request ทีละไตรมาส (วัด 2026-12-01: ทั้งปี/ครึ่งปี มักได้ HTTP 500 หลังรอ ~45 วิ,
                            ไตรมาส ~27 วิ ผ่าน, ยิงขนาน = 500 ทั้งหมด) ล้มเหลว -> แบ่งเป็นรายเดือน
  xinfadi.json              ตลาดซินฟาตี้ ปักกิ่ง ทุก ~10 วัน 2022 → (หยวน/斤 แยกต้นทาง × พันธุ์)
  vn.json                   ราคาสวนเวียดนาม (VND/kg) + ซินฟาตี้รายเดือน 2020-07 → จาก thitruongnongsan.gov.vn เฉพาะแถวทุเรียน
  export/{ปี}-{เดือน}.json   ไทยส่งออกทุเรียนรายเดือนแยกประเทศ (tradereport.moc.go.th) 2002 →
usage: python history.py [--only=moc,xfd,vn,exp] [--moc-min=8]
  --moc-min=N  เวลาสูงสุดของ MOC ต่อรอบ (นาที) ค่าเริ่มต้น 8 — ดึงย้อนหลังครั้งแรกใช้ค่าใหญ่ เช่น 120
"""
import os, sys, json, time, datetime, urllib.request, urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
H = os.path.join(HERE, "raw", "hist")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"
TODAY = datetime.date.today()
DAY = datetime.timedelta(days=1)
MOC = {"W14021": "ทุเรียนหมอนทอง ขายส่ง", "W14020": "ทุเรียนชะนี ขายส่ง"}
MOC_START = 2012


def req(url, data=None, headers=None, timeout=60):
    r = urllib.request.Request(url, data=data, headers={"User-Agent": UA, **(headers or {})})
    with urllib.request.urlopen(r, timeout=timeout) as x:
        return x.read().decode("utf-8")


def save(fn, obj):
    """เขียนเฉพาะเมื่อเนื้อหาเปลี่ยน (กัน git commit ทุกรอบ) คืน True ถ้าเขียน"""
    s = json.dumps(obj, ensure_ascii=False, indent=0, sort_keys=True)
    if os.path.exists(fn) and open(fn, encoding="utf-8").read() == s:
        return False
    os.makedirs(os.path.dirname(fn), exist_ok=True)
    with open(fn + ".tmp", "w", encoding="utf-8") as f:
        f.write(s)
    os.replace(fn + ".tmp", fn)
    return True


# ---------- MOC ----------
# วัด 2026-12-01: เซิร์ฟเวอร์ตอบช้า 15–50 วิ/ครั้ง ไม่ว่าช่วงสั้นหรือยาว (รายการสินค้าเฉย ๆ ยัง 37 วิ)
# คำขอที่เกิน ~45 วิ โดน gateway ตัด (500/504) -> ตอนเร็วขอรายไตรมาส (ได้ข้อมูลมากต่อครั้ง) ตอนช้าขอรายเดือน
# พลาดติดกัน 5 ครั้ง = เซิร์ฟเวอร์ล่ม -> พัก 5 นาที (โหมดดึงย้อนหลัง) หรือหยุดรอบนี้ (โหมดอัปเดตปกติ)
STATE = {"mode": "M", "fast": 0, "fail": 0}


def months(a, b):
    out, cur = [], a
    while cur <= b:
        nxt = (cur.replace(day=28) + 4 * DAY).replace(day=1)
        out.append((cur, min(nxt - DAY, b)))
        cur = nxt
    return out


def moc_get(pid, a, b):
    """คำขอเดียว คืน (dict|None, วินาที)"""
    url = f"https://dataapi.moc.go.th/gis-product-prices?product_id={pid}&from_date={a}&to_date={b}"
    t0 = time.time()
    try:
        d = json.loads(req(url, timeout=150))
        dt = time.time() - t0
        if isinstance(d, dict) and isinstance(d.get("price_list"), list):
            print(f"    {pid} {a}..{b}: {len(d['price_list'])} จุด {dt:.0f}s", flush=True)
            return d, dt
        if isinstance(d, dict) and "Bad Request" in str(d.get("error")):   # ช่วงที่ไม่มีข้อมูลเลย
            print(f"    {pid} {a}..{b}: ไม่มีข้อมูล {dt:.0f}s", flush=True)
            return {"product_id": pid, "price_list": [], "note": "Bad Request (no data)"}, dt
        err = str(d)[:60]
    except Exception as e:
        err, dt = str(e)[:60], time.time() - t0
    print(f"    {pid} {a}..{b}: พลาด ({err}) {dt:.0f}s", flush=True)
    return None, dt


def moc_try(pid, a, b, backfill):
    """ลองซ้ำจนได้ หรือคืน None เมื่อเซิร์ฟเวอร์ล่มต่อเนื่อง (โหมดปกติ)"""
    while True:
        os.utime(LOCK)
        d, dt = moc_get(pid, a, b)
        if d is not None:
            STATE["fail"] = 0
            STATE["fast"] = STATE["fast"] + 1 if dt < 22 else 0
            return d
        STATE["fail"] += 1
        STATE["fast"] = 0
        if STATE["fail"] % 5 == 0:
            if not backfill:
                return None
            print("    เซิร์ฟเวอร์ MOC ล่มติดกัน 5 ครั้ง พัก 5 นาที", flush=True)
            time.sleep(300)
        else:
            time.sleep(8)


def moc_quarter(pid, a, b, backfill):
    if STATE["mode"] == "Q":
        d, dt = moc_get(pid, a, b)
        if d is not None:
            STATE["fail"] = 0
            return d
        STATE["mode"], STATE["fast"] = "M", 0
        time.sleep(5)
    got = []
    for x, y in months(a, b):
        d = moc_try(pid, x, y, backfill)
        if d is None:
            return None
        got.append(d)
        time.sleep(2)
    if STATE["fast"] >= 3:   # รายเดือนเร็วติดกัน 3 ครั้ง -> กลับไปขอรายไตรมาส
        STATE["mode"] = "Q"
    base = dict(got[0])
    base["price_list"] = [p for g in got for p in g.get("price_list", [])]
    return base


LOCK = os.path.join(H, "moc.lock")


def backfill_done():
    """ไตรมาสเก่า (จบเกิน 60 วันแล้ว) ของทุกสินค้ามีไฟล์ complete ครบ"""
    for pid in MOC:
        for y in range(MOC_START, TODAY.year + 1):
            for q in (1, 2, 3, 4):
                b = (datetime.date(y, 3 * q, 28) + 4 * DAY).replace(day=1) - DAY
                if b >= TODAY - 60 * DAY:
                    continue
                fn = os.path.join(H, "moc", f"{pid}_{y}Q{q}.json")
                if not (os.path.exists(fn) and json.load(open(fn, encoding="utf-8")).get("complete")):
                    return False
    return True


def moc(budget_min):
    """ยิง MOC ได้ทีละ process เดียว (ซ้อนกัน = 500 ทั้งคู่) — ล็อกที่ไม่ขยับเกิน 20 นาที ถือว่าค้าง"""
    os.makedirs(H, exist_ok=True)
    if os.environ.get("MOC_REQUIRE_BACKFILL") and not backfill_done():   # GitHub Actions: ไม่เริ่มดึง 2012→ เอง
        print("  MOC: ข้อมูลย้อนหลังยังไม่ครบใน repo ข้าม (ให้เครื่อง local ดึงย้อนหลังก่อน)", flush=True)
        return
    if os.path.exists(LOCK) and time.time() - os.path.getmtime(LOCK) < 20 * 60:
        print("  MOC: มีอีก process กำลังดึงอยู่ ข้ามรอบนี้", flush=True)
        return
    with open(LOCK, "w") as f:
        f.write(str(os.getpid()))
    try:
        moc_run(budget_min)
    finally:
        try:
            os.remove(LOCK)
        except OSError:
            pass


def moc_run(budget_min):
    end, backfill = time.time() + budget_min * 60, budget_min > 30
    for pid in MOC:
        for y in range(MOC_START, TODAY.year + 1):
            for q in (1, 2, 3, 4):
                a = datetime.date(y, 3 * q - 2, 1)
                b = min((datetime.date(y, 3 * q, 28) + 4 * DAY).replace(day=1) - DAY, TODAY)
                if a > TODAY:
                    continue
                fn = os.path.join(H, "moc", f"{pid}_{y}Q{q}.json")
                if os.path.exists(fn) and json.load(open(fn, encoding="utf-8")).get("complete"):
                    continue
                if time.time() > end:
                    print("  MOC: หมดเวลารอบนี้ ที่เหลือทำต่อรอบหน้า", flush=True)
                    return
                d = moc_quarter(pid, a, b, backfill)
                if d is None:
                    print("  MOC: เซิร์ฟเวอร์ล่ม หยุดรอบนี้", flush=True)
                    return
                final = b < TODAY - 60 * DAY   # ช่วงเก่ากว่า 60 วัน ถือว่านิ่งแล้ว ไม่ดึงซ้ำ
                d.update(window=[a.isoformat(), b.isoformat()], complete=final)
                save(fn, d)
                os.utime(LOCK)   # ยังทำงานอยู่
                time.sleep(2)


# ---------- ซินฟาตี้ ----------
def xinfadi():
    rows, page = {}, 1
    while True:
        p = dict(limit=300, current=page, pubDateStartTime="2022/01/01", pubDateEndTime=TODAY.strftime("%Y/%m/%d"),
                 prodPcatid="", prodCatid="", prodName="榴莲")
        d = json.loads(req("http://www.xinfadi.com.cn/getPriceData.html", data=urllib.parse.urlencode(p).encode(), timeout=30,
                           headers={"Referer": "http://www.xinfadi.com.cn/priceDetail.html", "X-Requested-With": "XMLHttpRequest",
                                    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"}))
        lst = d.get("list") or []
        for r in lst:
            rows[str(r["id"])] = {k: r.get(k) for k in ("id", "prodName", "pubDate", "lowPrice", "avgPrice", "highPrice",
                                                        "place", "specInfo", "unitInfo")}
        if len(lst) < 300 or page >= 30:
            break
        page += 1
        time.sleep(1)
    out = sorted(rows.values(), key=lambda r: (r["pubDate"] or "", str(r["id"])))
    print(f"  ซินฟาตี้: {len(out)} แถว {out[0]['pubDate'][:10] if out else '-'} → {out[-1]['pubDate'][:10] if out else '-'}"
          f"{' (เปลี่ยน)' if save(os.path.join(H, 'xinfadi.json'), out) else ''}", flush=True)


# ---------- เวียดนาม ----------
def vn():
    d = json.loads(req("https://thitruongnongsan.gov.vn/vn/api_nganhhang.ashx?ma=RAUQUA", timeout=120))
    out = []
    for t in d.get("tables", []):
        for r in t.get("rows", []):
            if "sầu riêng" not in (r.get("n") or "").lower():
                continue
            pts = [[p, v] for p, v in zip(t.get("periods", []), r.get("v") or []) if v is not None]
            out.append({"table": t.get("id"), "title": t.get("t"), "unit": t.get("unit"), "freq": t.get("freq"),
                        "upd": t.get("upd"), "series": r["n"], "points": pts})
    n = sum(len(s["points"]) for s in out)
    print(f"  เวียดนาม: {len(out)} ชุด {n} จุด{' (เปลี่ยน)' if save(os.path.join(H, 'vn.json'), out) else ''}", flush=True)


# ---------- ส่งออกไทย ----------
def export():
    last = TODAY.replace(day=1) - DAY          # เดือนล่าสุดที่ครบ (เดือนปัจจุบันยังเป็น 0)
    y, m, got = 2002, 1, 0
    while (y, m) <= (last.year, last.month):
        fn = os.path.join(H, "export", f"{y}-{m:02d}.json")
        recent = (last.year * 12 + last.month) - (y * 12 + m) < 3   # 3 เดือนล่าสุดอาจถูกแก้ ดึงซ้ำ
        if not os.path.exists(fn) or recent:
            rows = None
            for hs in (("0810600", "08106000") if y <= 2006 else ("08106000",)):   # 2002–2006 ใช้รหัส 7 หลัก
                try:
                    rows = json.loads(req(f"https://tradereport.moc.go.th/api/exportharmonizecountries?year={y}"
                                          f"&month={m:02d}&hs_code={hs}&limit=200", timeout=60))
                except Exception as e:
                    print(f"    ส่งออก {y}-{m:02d} {hs}: พลาด {str(e)[:60]}", flush=True)
                    rows = None
                if rows:
                    break
                time.sleep(0.3)
            if rows is not None:
                got += save(fn, rows)
            time.sleep(0.3)
        m += 1
        if m > 12:
            y, m = y + 1, 1
    n = len([f for f in os.listdir(os.path.join(H, "export"))]) if os.path.isdir(os.path.join(H, "export")) else 0
    print(f"  ส่งออกไทย: {n} เดือน (ใหม่/เปลี่ยน {got}) ถึง {last:%Y-%m}", flush=True)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    # HIST_ONLY (env) ใช้ใน GitHub Actions เช่น ปิด MOC ชั่วคราวระหว่างเครื่องนี้ดึงย้อนหลัง
    only = next((a.split("=")[1].split(",") for a in sys.argv if a.startswith("--only=")),
                (os.environ.get("HIST_ONLY") or "vn,xfd,exp,moc").split(","))
    budget = next((float(a.split("=")[1]) for a in sys.argv if a.startswith("--moc-min=")), 8.0)
    for key, fn in (("vn", vn), ("xfd", xinfadi), ("exp", export), ("moc", lambda: moc(budget))):
        if key not in only:
            continue
        t0 = time.time()
        try:
            fn()
        except Exception as e:   # แหล่งไหนล่ม ข้ามไป ไม่ให้รอบอัปเดตรายวันพัง
            print(f"  {key}: FAIL {str(e)[:120]}", flush=True)
        print(f"  [{key} {time.time() - t0:.0f}s]", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
