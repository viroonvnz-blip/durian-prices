"""อัตราแลกเปลี่ยนรายวัน เก็บไว้ใน raw/fx/ (ดึงเฉพาะที่ยังไม่มี)
  หยวน -> บาท, USD : ECB ผ่าน api.frankfurter.dev (วันหยุดไม่มีอัตรา ใช้วันทำการก่อนหน้า)
  หยวน -> ด่อง     : currency-api (fawazahmed0) เพราะ ECB ไม่มีด่อง — มีตั้งแต่ 2024-03-02
                     ก่อนหน้านั้นใช้ ด่อง/USD เฉลี่ยรายปีของ World Bank × USD/หยวน (ECB) ของวันนั้น (ค่าประมาณ)
  ย้อนหลังถึง 2002 สำหรับข้อมูลหลายปี (history.py)
usage: python fx.py
"""
import os, re, sys, json, time, datetime, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
FX = os.path.join(HERE, "raw", "fx")
ECB = os.path.join(FX, "ecb_cny.json")
VND = os.path.join(FX, "vnd_per_cny.json")
WB = os.path.join(FX, "wb_vnd_per_usd.json")
FX_START = 2002
VND_API_START = datetime.date(2024, 3, 2)
UA = {"User-Agent": "Mozilla/5.0 durian-stats"}


def _get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
        return json.loads(r.read().decode())


def _load(fn):
    try:
        return json.load(open(fn, encoding="utf-8"))
    except Exception:
        return {}


def _save(fn, d):
    tmp = fn + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dict(sorted(d.items())), f, ensure_ascii=False, indent=0)
    os.replace(tmp, fn)


def page_dates():
    return sorted(f[:10] for f in os.listdir(os.path.join(HERE, "raw")) if re.match(r"\d{4}-\d\d-\d\d\.html$", f))


def update():
    os.makedirs(FX, exist_ok=True)
    ds = page_dates()
    if not ds:
        return
    today = datetime.date.today()
    ecb = _load(ECB)
    for y in range(FX_START, today.year + 1):   # ทีละปี (ปีเก่าที่มีครบแล้วไม่ดึงซ้ำ)
        have = sum(1 for d in ecb if d.startswith(f"{y}-"))
        if y < today.year and have >= 240:
            continue
        try:
            r = _get(f"https://api.frankfurter.dev/v1/{y}-01-01..{min(datetime.date(y, 12, 31), today)}?base=CNY&symbols=THB,USD")
            for d, v in r.get("rates", {}).items():
                ecb[d] = {"THB": v["THB"], "USD": v["USD"]}
        except Exception as e:
            print(f"fx ECB {y} FAIL {e}")
    _save(ECB, ecb)
    wb = _load(WB)
    if not wb or str(today.year - 2) not in wb:
        try:
            r = _get(f"https://api.worldbank.org/v2/country/VNM/indicator/PA.NUS.FCRF?format=json&date={FX_START}:{today.year}&per_page=100")
            wb = {x["date"]: x["value"] for x in r[1] if x.get("value")}
            _save(WB, wb)
        except Exception as e:
            print(f"fx World Bank FAIL {e}")
    vnd = _load(VND)
    got = 0
    weekly, w = [], VND_API_START
    while w <= today:   # รายสัปดาห์สำหรับข้อมูลหลายปี + รายวันสำหรับวันที่มีหน้ารายงาน
        weekly.append(w.isoformat())
        w += datetime.timedelta(days=7)
    for d in sorted(set(ds) | set(weekly)):   # วันละ 1 request เฉพาะวันที่ยังไม่มี
        if d in vnd:
            continue
        for url in (f"https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@{d}/v1/currencies/cny.min.json",
                    f"https://{d}.currency-api.pages.dev/v1/currencies/cny.min.json"):
            try:
                vnd[d] = round(_get(url)["cny"]["vnd"], 2)
                got += 1
                break
            except Exception:
                continue
        time.sleep(0.2)
    _save(VND, vnd)
    print(f"fx: ECB {len(ecb)} วัน ({min(ecb) if ecb else '-'} → {max(ecb) if ecb else '-'}) · "
          f"VND {len(vnd)} วัน (ใหม่ {got}) · ขาด VND {len([d for d in ds if d not in vnd])} วัน · World Bank {len(wb)} ปี")


def table():
    """{date: {'THB':บาท/หยวน, 'USD':USD/หยวน, 'VND':ด่อง/หยวน, 'vnd_est':bool}} รายวันตั้งแต่ 2002
    วันหยุด/วันที่ไม่มี ใช้ค่าวันก่อนหน้าที่ใกล้สุด"""
    ecb, vnd, wb = _load(ECB), _load(VND), _load(WB)
    if not ecb:
        return {}
    d, end = datetime.date.fromisoformat(min(ecb)), datetime.date.today()
    out, last_e, last_v = {}, None, None
    while d <= end:
        k = d.isoformat()
        last_e = ecb.get(k, last_e)
        if d >= VND_API_START:
            last_v = vnd.get(k, last_v)
        if last_e:
            v, est = last_v, False
            if v is None:   # ก่อนมี currency-api: ด่อง/USD รายปี (World Bank) × USD/หยวน ของวันนั้น
                wy = wb.get(str(d.year)) or (wb[max(wb)] if wb else None)
                v, est = (round(wy * last_e["USD"], 2) if wy else None), True
            out[k] = {"THB": last_e["THB"], "USD": last_e["USD"], "VND": v, **({"vnd_est": True} if est else {})}
        d += datetime.timedelta(days=1)
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    update()
