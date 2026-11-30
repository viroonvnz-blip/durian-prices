"""อัตราแลกเปลี่ยนรายวัน เก็บไว้ใน raw/fx/ (ดึงเฉพาะที่ยังไม่มี)
  หยวน -> บาท, USD : ECB ผ่าน api.frankfurter.dev (วันหยุดไม่มีอัตรา ใช้วันทำการก่อนหน้า)
  หยวน -> ด่อง     : currency-api (fawazahmed0) เพราะ ECB ไม่มีด่อง
usage: python fx.py
"""
import os, re, sys, json, time, datetime, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
FX = os.path.join(HERE, "raw", "fx")
ECB = os.path.join(FX, "ecb_cny.json")
VND = os.path.join(FX, "vnd_per_cny.json")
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
    start = (datetime.date.fromisoformat(ds[0]) - datetime.timedelta(days=14)).isoformat()
    today = datetime.date.today().isoformat()
    ecb = _load(ECB)
    try:   # ช่วงเดียวทั้งก้อน 1 request (ข้อมูลย้อนหลังของ ECB ไม่เปลี่ยน)
        r = _get(f"https://api.frankfurter.dev/v1/{start}..{today}?base=CNY&symbols=THB,USD")
        for d, v in r.get("rates", {}).items():
            ecb[d] = {"THB": v["THB"], "USD": v["USD"]}
        _save(ECB, ecb)
    except Exception as e:
        print(f"fx ECB FAIL {e}")
    vnd = _load(VND)
    got = 0
    for d in ds:   # วันละ 1 request เฉพาะวันที่ยังไม่มี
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
          f"VND {len(vnd)} วัน (ใหม่ {got}) · ขาด VND {len([d for d in ds if d not in vnd])} วัน")


def table():
    """{date: {'THB':บาท/หยวน, 'USD':USD/หยวน, 'VND':ด่อง/หยวน}} — วันที่ไม่มี ใช้วันก่อนหน้าที่ใกล้สุด"""
    ecb, vnd = _load(ECB), _load(VND)
    if not ecb:
        return {}
    first = min(min(ecb), min(vnd) if vnd else min(ecb))
    d, end = datetime.date.fromisoformat(first), datetime.date.today()
    out, last_e, last_v = {}, None, None
    while d <= end:
        k = d.isoformat()
        last_e = ecb.get(k, last_e)
        last_v = vnd.get(k, last_v)
        if last_e:
            out[k] = {"THB": last_e["THB"], "USD": last_e["USD"], "VND": last_v}
        d += datetime.timedelta(days=1)
    if vnd:   # วันแรก ๆ ก่อนมีด่อง ใช้ค่าแรกที่มี
        v0 = vnd[min(vnd)]
        for k in out:
            if out[k]["VND"] is None:
                out[k]["VND"] = v0
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    update()
