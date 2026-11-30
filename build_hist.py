"""raw/hist/ -> data/hist_*.csv + data/history.json (+ ตารางใน durian.sqlite)
  hist_moc.csv      ราคาขายส่งไทยรายวัน (บาท/กก. ต่ำ–สูง) ตัดวันนอกฤดูที่เป็น 0 ออก
  hist_xinfadi.csv  ซินฟาตี้ ปักกิ่ง (หยวน/斤 ต่ำ/เฉลี่ย/สูง + หยวน/กก.)
  hist_vn.csv       ราคาสวนเวียดนาม (ด่อง/กก.) + ซินฟาตี้เฉลี่ยรายเดือน (หยวน/斤)
  hist_export.csv   ไทยส่งออกทุเรียนรายเดือนแยกประเทศ (กก., USD, บาท) เดือนที่ยังเป็น 0 ทั้งหมดตัดออก
usage: python build_hist.py   (รันหลัง build.py)
"""
import os, re, sys, csv, json, glob, sqlite3, time
import fx

HERE = os.path.dirname(os.path.abspath(__file__))
H, OUT = os.path.join(HERE, "raw", "hist"), os.path.join(HERE, "data")
MOC_NAME = {"W14021": "หมอนทอง", "W14020": "ชะนี"}
XFD_KEY = {("泰国", ""): "th", ("泰国", "金枕"): "th", ("越南", "干尧"): "vn_ri6", ("越南", "金枕"): "vn_mt", ("越南", ""): "vn"}


def load(fn, default):
    try:
        return json.load(open(fn, encoding="utf-8"))
    except Exception:
        return default


def write_csv(path, rows):
    if not rows:
        return
    with open(path + ".tmp", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    os.replace(path + ".tmp", path)


def f(x):
    try:
        v = float(str(x).replace(",", ""))
        return v
    except (TypeError, ValueError):
        return None


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    # MOC: หลายไฟล์ (ครึ่งปี) -> รายวัน, วันซ้ำเอาไฟล์หลังสุด, ตัด 0
    moc, n_zero = {}, 0
    for fn in sorted(glob.glob(os.path.join(H, "moc", "*.json"))):
        d = load(fn, {})
        pid = d.get("product_id") or os.path.basename(fn).split("_")[0]
        for p in d.get("price_list") or []:
            lo, hi = f(p.get("price_min")), f(p.get("price_max"))
            if not lo and not hi:
                n_zero += 1
                continue
            moc[(pid, p["date"][:10])] = (lo or hi, hi or lo)
    moc_rows = [{"date": dt, "product_id": pid, "product": MOC_NAME.get(pid, pid), "price_min": lo, "price_max": hi,
                 "mid": (lo + hi) / 2, "unit": "บาท/กก."} for (pid, dt), (lo, hi) in sorted(moc.items(), key=lambda x: (x[0][1], x[0][0]))]

    xfd_rows = []
    for r in load(os.path.join(H, "xinfadi.json"), []):
        lo, av, hi = f(r.get("lowPrice")), f(r.get("avgPrice")), f(r.get("highPrice"))
        xfd_rows.append({"date": (r.get("pubDate") or "")[:10], "origin": r.get("place") or "", "variety": r.get("specInfo") or "",
                         "low": lo, "avg": av, "high": hi, "unit": r.get("unitInfo") or "斤",
                         "avg_cny_per_kg": av * 2 if av is not None and (r.get("unitInfo") or "斤") == "斤" else None,
                         "series": XFD_KEY.get((r.get("place") or "", r.get("specInfo") or ""), "other")})

    vn_rows = []
    for s in load(os.path.join(H, "vn.json"), []):
        name = s["series"]
        m = re.match(r"Sầu riêng\s+(\S+)\s*\((loại [^)]+)\)\s*–\s*Thu mua\s*–\s*(.+)$", name)
        for p, v in s["points"]:
            vn_rows.append({"date": p if len(p) == 10 else p + "-15", "period": p, "source": s["table"], "series": name,
                            "variety": m.group(1) if m else "", "grade": m.group(2).replace("loại ", "") if m else "",
                            "province": m.group(3) if m else "", "value": v, "unit": s["unit"]})

    exp_rows = []
    for fn in sorted(glob.glob(os.path.join(H, "export", "*.json"))):
        rows = load(fn, [])
        if not any(f(r.get("quantity")) for r in rows):   # เดือนที่ยังไม่มีตัวเลข (เดือนล่าสุด)
            continue
        for r in rows:
            q = f(r.get("quantity"))
            if not q:
                continue
            exp_rows.append({"year": int(r["year"]), "month": int(r["month"]), "date": f"{int(r['year'])}-{int(r['month']):02d}-15",
                             "country_code": r.get("country_code"), "country_th": r.get("country_name_th"),
                             "country_en": r.get("country_name_en"), "quantity_kg": q,
                             "value_usd": f(r.get("value_usd")), "value_baht": f(r.get("value_baht"))})

    os.makedirs(OUT, exist_ok=True)
    for name, rows in (("hist_moc", moc_rows), ("hist_xinfadi", xfd_rows), ("hist_vn", vn_rows), ("hist_export", exp_rows)):
        write_csv(os.path.join(OUT, name + ".csv"), rows)
    db = os.path.join(OUT, "durian.sqlite")
    if os.path.exists(db):
        con = sqlite3.connect(db)
        for name, rows in (("hist_moc", moc_rows), ("hist_xinfadi", xfd_rows), ("hist_vn", vn_rows), ("hist_export", exp_rows)):
            if not rows:
                continue
            cols = list(rows[0].keys())
            con.execute(f"DROP TABLE IF EXISTS {name}")
            con.execute(f"CREATE TABLE {name} ({', '.join(cols)})")
            con.executemany(f"INSERT INTO {name} VALUES ({', '.join('?' * len(cols))})", [tuple(r[c] for c in cols) for r in rows])
        con.commit()
        con.close()

    # history.json (กะทัดรัด) สำหรับ dashboard
    rates = fx.table()
    dates = {r["date"] for r in moc_rows + xfd_rows + vn_rows + exp_rows}
    top = {}
    for r in exp_rows:
        top[r["country_code"]] = top.get(r["country_code"], 0) + r["quantity_kg"]
    top3 = [c for c, _ in sorted(top.items(), key=lambda x: -x[1])[:3]]
    exp_m = {}
    for r in exp_rows:   # รวมรายเดือน: 3 ประเทศหลัก + อื่น ๆ
        k = r["date"]
        e = exp_m.setdefault(k, {"kg": {}, "usd": 0.0, "thb": 0.0, "kg_all": 0.0, "cn_kg": 0.0, "cn_usd": 0.0, "cn_thb": 0.0})
        g = r["country_code"] if r["country_code"] in top3 else "OTHER"
        e["kg"][g] = e["kg"].get(g, 0) + r["quantity_kg"]
        e["kg_all"] += r["quantity_kg"]; e["usd"] += r["value_usd"] or 0; e["thb"] += r["value_baht"] or 0
        if r["country_code"] == "CN":
            e["cn_kg"] += r["quantity_kg"]; e["cn_usd"] += r["value_usd"] or 0; e["cn_thb"] += r["value_baht"] or 0
    names = {r["country_code"]: r["country_th"] for r in exp_rows}
    hist = {
        "built": time.strftime("%Y-%m-%d %H:%M"),
        "moc": {pid: {"name": MOC_NAME.get(pid, pid), "pts": [[r["date"], r["price_min"], r["price_max"]] for r in moc_rows if r["product_id"] == pid]}
                for pid in sorted({r["product_id"] for r in moc_rows})},
        "xfd": {k: [[r["date"], r["low"], r["avg"], r["high"]] for r in xfd_rows if r["series"] == k and r["avg"] is not None]
                for k in sorted({r["series"] for r in xfd_rows}) if k != "other"},
        "xfd_month": [[r["date"], r["value"]] for r in vn_rows if "xinfadi" in r["source"]],
        "vn": {},
        "exp": {"top": top3, "names": {**{c: names.get(c, c) for c in top3}, "OTHER": "อื่น ๆ"},
                "m": [[d, v["kg"], v["kg_all"], v["usd"], v["thb"], v["cn_kg"], v["cn_usd"], v["cn_thb"]] for d, v in sorted(exp_m.items())]},
        "fx": {d: rates[d] for d in sorted(dates) if d in rates},
        "counts": {"moc": len(moc_rows), "moc_zero_dropped": n_zero, "xfd": len(xfd_rows), "vn": len(vn_rows), "exp": len(exp_rows),
                   "moc_files": len(glob.glob(os.path.join(H, "moc", "*.json")))},
    }
    for r in vn_rows:
        if "xinfadi" in r["source"]:
            continue
        s = hist["vn"].setdefault(r["series"], {"variety": r["variety"], "grade": r["grade"], "province": r["province"], "pts": []})
        s["pts"].append([r["date"], r["value"]])
    fn = os.path.join(OUT, "history.json")
    with open(fn + ".tmp", "w", encoding="utf-8") as fo:
        json.dump(hist, fo, ensure_ascii=False, separators=(",", ":"))
    os.replace(fn + ".tmp", fn)
    span = lambda rows: f"{min(r['date'] for r in rows)} → {max(r['date'] for r in rows)}" if rows else "-"
    print(f"ย้อนหลัง: MOC {len(moc_rows):,} วัน-สินค้า ({span(moc_rows)}, ตัด 0 ออก {n_zero:,}) · ซินฟาตี้ {len(xfd_rows)} ({span(xfd_rows)}) · "
          f"เวียดนาม {len(vn_rows):,} ({span(vn_rows)}) · ส่งออก {len(exp_rows):,} แถว ({span(exp_rows)}) · history.json {os.path.getsize(fn) / 1e3:.0f} KB")


if __name__ == "__main__":
    main()
