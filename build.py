"""raw/*.html -> data/ (CSV + SQLite + dashboard.json)
usage: python build.py
  data/all_tables_long.csv   ทุกเซลล์ทุกตาราง (ไม่ตีความ ไว้ตรวจย้อน)
  data/market_prices.csv     ราคาตลาดจีน แยกรายการ + ตัวเลข low/high/mid, kg/กล่อง, หยวน/กก.
  data/origin_vn.csv         ราคาสวนเวียดนาม (พันด่อง/กก.) ตามเขต × เกรด
  data/durian.sqlite         3 ตารางข้างบน
  data/dashboard.json        สรุปให้ dashboard
วันที่ใช้ทำสถิติ = report_date (วันที่ของรายงาน) ไม่ใช่วันที่หน้าเว็บ เพราะหลายหน้าแสดงรายงานซ้ำของวันก่อน
"""
import os, re, sys, csv, json, sqlite3, statistics, datetime
from collections import defaultdict
from parse import parse
import fx

HERE = os.path.dirname(os.path.abspath(__file__))
RAW, OUT = os.path.join(HERE, "raw"), os.path.join(HERE, "data")
DATE = re.compile(r"(20\d\d-\d\d-\d\d)")
NUM = r"(\d+(?:,\d{3})*(?:\.\d+)?)"
RANGE = re.compile(NUM + r"\s*(?:[–\-~至]\s*" + NUM + r")?")
KG = re.compile(r"(\d+(?:\.\d+)?)(?:\s*[–\-~]\s*(\d+(?:\.\d+)?))?\s*(?:kg|KG|Kg|公斤)")
JIN = re.compile(r"(\d+(?:\.\d+)?)(?:\s*[–\-~]\s*(\d+(?:\.\d+)?))?\s*斤")
GRADE = re.compile(r"(?<![A-Za-z])([AB])(?![A-Za-z])")
QUAL = ["精品", "优质", "好货", "中上", "中等", "一般", "普通", "基础", "差货", "好"]
CITY = ["昆明金马", "昆明", "广州", "嘉兴", "高碑店", "重庆", "西安", "郑州", "万邦", "上海", "临沂", "孝感",
        "南昌", "沈阳", "华东", "成都", "北京", "长沙", "武汉", "杭州", "南宁", "无锡", "苏州", "合肥", "济南"]
PERKG_OK = (8, 200)   # หยวน/กก. นอกช่วงนี้ถือว่าแปลผิด ไม่เอาเข้าสถิติ


def num(s):
    return float(s.replace(",", ""))


def rng(s):
    """'950–1,050' -> (950, 1050); 'ประมาณ 600' -> (600, 600)"""
    m = RANGE.search(s or "")
    if not m:
        return None
    lo = num(m.group(1))
    hi = num(m.group(2)) if m.group(2) else lo
    if hi < lo:
        return None
    return lo, hi


def weight_kg(s):
    m = KG.search(s)
    if m:
        a = float(m.group(1)); b = float(m.group(2) or a)
        return (a + b) / 2
    m = JIN.search(s)
    if m:
        a = float(m.group(1)); b = float(m.group(2) or a)
        return (a + b) / 4
    return None


def grade(s):
    m = GRADE.search(s)
    if m:
        return m.group(1)
    if "一级" in s:
        return "A"
    if "二级" in s:
        return "B"
    return ""


def qual(s):
    return next((q for q in QUAL if q in s), "")


def kind(label):
    if re.search(r"走|成交", label):
        return "走价/成交"
    if re.search(r"开|喊", label):
        return "开价"
    if "参考" in label:
        return "参考价"
    return ""


def city(m):
    c = next((c for c in CITY if m.startswith(c)), "")
    return "郑州" if c == "万邦" else ("昆明" if c == "昆明金马" else c) or re.split(r"[·／｜]", m)[0]


LABEL = re.compile(r"^([^\d—]*?)：")


def peel(seg):
    """'报价属性及原值：市场参考：约330' -> (['报价属性及原值','市场参考'], '约', '约330')"""
    labels = []
    seg = seg.strip()
    while True:
        m = LABEL.match(seg)
        if not m:
            break
        labels.append(m.group(1))
        seg = seg[m.end():].strip()
    lead = re.match(r"^([^\d—]*)", seg).group(1)   # ตัวหนังสือนำหน้าเลข เช่น '开约' '预计走约'
    return labels, lead, seg


def kind_of(labels, lead):
    return kind(lead) or (kind(labels[-1]) if labels else "") or kind(" ".join(labels))


def split_spec(spec, n):
    """แยกสเปกให้ได้ n ชิ้น ตามจำนวนราคา; แยกไม่ลงตัว -> None"""
    if n == 1:
        return [spec]
    if spec.count("；") == n - 1:
        return spec.split("；")
    if "：" in spec:
        pre, opts = spec.split("：", 1)
        o = re.split(r"[／;；]", opts)
        if len(o) == n:
            return [pre + x for x in o]
    for sep in ("／", "/", "；", "，", "[／；]"):
        o = re.split(sep, spec)
        if len(o) == n and all(x.strip() for x in o):
            return o
    return None


SHARED = re.compile(r"均|同组|同档|同规格|同上")
ONLY_Q = re.compile(r"[AB]?(一级|二级)?(精品|优质|好货|好|中上|中等|一般|普通|基础|差货)?货?")


def share_kg(spec, part):
    """ชิ้นที่ไม่มีน้ำหนัก ใช้น้ำหนักของทั้งสเปกได้ไหม: ได้เมื่อเขียนว่า '均10kg' หรือชิ้นนั้นมีแค่คำบอกเกรด/คุณภาพ"""
    p = part.strip(" ，,")
    return bool(SHARED.search(spec)) or (p != "" and ONLY_Q.fullmatch(p) is not None)


def items(spec, price):
    """คืน list ของ (spec_part, kind, value_text) — แยกตามชนิดราคา (เปิด/ปิด) และหลายสเปกในบรรทัดเดียว"""
    spec = re.sub(r"原文标记\s*[A-Z／/、]*$", "", spec).strip(" ，,")
    segs = [s for s in re.split(r"[；，]", price) if s.strip()]
    peeled = [peel(s) for s in segs]
    kinds = [kind_of(l, lead) for l, lead, _ in peeled]
    if len(segs) > 1 and all(kinds) and len(set(kinds)) > 1:
        groups = [(k, v) for k, (_, _, v) in zip(kinds, peeled)]   # หลายชนิดราคา (开/走/参考) สเปกเดียว
    else:
        l0, lead0, body = peel(price)
        groups = [(kind_of(l0, lead0), body)]
    out = []
    for k, val in groups:
        vals = [v for v in re.split(r"[／;；]", val)
                if rng(v) and not re.match(r"^\D*(个别|另|其中|少量)", v)]
        if not vals:
            continue
        parts = split_spec(spec, len(vals))
        ok = parts is not None
        jin = bool(re.search(r"元[／/]斤", val))
        for i, v in enumerate(vals):
            out.append(((parts[i] if ok else spec).strip(), k, v.strip(), ok, jin))
    return out or [(spec, "", price, False, False)]


def market_rows(p, page_date):
    rows = []
    for e in p["entries"]:
        sub = next((s["sub"] for s in p["sections"] if s["section"] == e["variety"]), "")
        rows.append((sub, e["variety"], e["market"], e["spec"], e["price"], e["note"]))
    for t in p["tables"]:   # รูปแบบเก่า 13–19 ต.ค.: section '市场价格样本 · 泰国金枕'
        if t["section"].startswith("市场价格样本"):
            sub = next((s["sub"] for s in p["sections"] if s["section"] == t["section"]), "")
            v = t["section"].split("·")[-1].strip()
            for r in t["rows"]:
                if len(r) >= 3:
                    rows.append((sub, v, r[0].replace("｜", "·"), r[1], r[2], r[3] if len(r) > 3 else ""))
    out = []
    for sub, variety, market, spec, price, note in rows:
        m = DATE.search(sub)
        rd = m.group(1) if m else page_date
        base = {"report_date": rd, "page_date": page_date, "variety": variety, "market_raw": market,
                "city": city(market), "spec_raw": spec, "price_raw": price}
        whole_kg = weight_kg(spec)
        g0 = grade(spec)
        for part, k, val, ok, jin in items(spec, price):
            r = rng(val)
            kg = weight_kg(part) or (whole_kg if ok and share_kg(spec, part)
                                     and len(set(KG.findall(spec) + JIN.findall(spec))) <= 1 else None)
            unit = "元/斤" if jin else ("元/箱" if r and r[0] >= 80 else "")
            lo, hi = r if r else (None, None)
            mid = (lo + hi) / 2 if r else None
            perkg = None
            if mid is not None:
                if unit == "元/斤":
                    perkg = mid * 2
                elif unit == "元/箱" and kg:
                    perkg = mid / kg
            good = bool(ok and perkg and PERKG_OK[0] <= perkg <= PERKG_OK[1])
            out.append({**base, "spec": part, "grade": grade(part) or g0, "quality": qual(part),
                        "kind": k, "value_raw": val, "approx": "约" in val or "左右" in val,
                        "low": lo, "high": hi, "mid": mid, "unit": unit, "box_kg": kg,
                        "yuan_per_kg": round(perkg, 2) if perkg else None, "use_in_stats": good})
    return out


VARIETY_VN = [("干尧", "Ri6 干尧"), ("Ri6", "Ri6 干尧"), ("Ri 6", "Ri6 干尧"), ("猫山王", "猫山王"), ("黑刺", "黑刺")]
# จังหวัด/ภาค: ตรวจตามลำดับ (เช่น '林同货送湄公河' = ของลัมดง)
PROVINCE = [("林同", ["林同", "保禄", "禄南", "Lâm Đồng", "Bảo Lộc"]),
            ("得乐", ["得乐", "福安", "邦湖", "克容能", "Ea", "Buôn", "Phước", "Cư M"]),
            ("湄公河", ["湄公河", "丐礼", "丐贝", "槟知", "前江", "永隆", "芹苴", "Mekong", "西南"])]


def province(label):
    return next((p for p, keys in PROVINCE if any(k in label for k in keys)), "其他/未注明")


def origin_vn_rows(p, page_date):
    out = []
    for s in p["sections"]:
        if "越南" not in s["section"] or "产地" not in s["section"]:
            continue
        tabs = [t for t in p["tables"] if t["section"] == s["section"]]
        if not tabs:
            continue
        t = tabs[0]
        m = DATE.search(s["sub"])
        rd = m.group(1) if m else page_date
        h = t["head"]
        gcol = {}
        for i, c in enumerate(h):
            g = re.search(r"([ABC])(?:果|级)", c)
            if g and g.group(1) not in gcol:
                gcol[g.group(1)] = i
        rcol = next((i for i, c in enumerate(h) if "产区" in c), 0)
        vcol = next((i for i, c in enumerate(h) if c == "品种"), None)
        for r in t["rows"]:
            if len(r) != len(h):
                continue
            label = r[rcol]
            variety = r[vcol] if vcol is not None else next(
                (v for k, v in VARIETY_VN if k in label), "越南金枕")
            for g, i in gcol.items():
                v = r[i]
                x = rng(v)
                out.append({"report_date": rd, "page_date": page_date, "section": s["section"],
                            "variety": variety, "region_label": label, "region": province(label),
                            "grade": g, "value_raw": v,
                            "low": x[0] if x else None, "high": x[1] if x else None,
                            "mid": (x[0] + x[1]) / 2 if x else None, "unit": "千越盾/kg",
                            "use_in_stats": bool(x) and "；" not in v and 5 <= x[0] <= 300})
    return out


CNT = re.compile(r"^约?\s*(\d+(?:\.\d+)?)(?:\s*[—–\-~]\s*(\d+(?:\.\d+)?))?\s*(?:柜|吨)?$")


def cnt(s):
    """'159—192' -> (159, 192) · '120.40' -> (120.4, 120.4) · '—' / ข้อความ -> None"""
    m = CNT.match((s or "").replace(",", "").strip())
    if not m:
        return None
    a = float(m.group(1)); b = float(m.group(2) or a)
    return (min(a, b), max(a, b))


def row_date(s, page_date):
    """'11-23' / '11月23日' -> ISO (ปีเดาจากวันที่หน้า: เดือนที่มากกว่าเดือนหน้า+1 = ปีก่อน)"""
    m = re.match(r"^\s*(\d{1,2})\s*[-月/]\s*(\d{1,2})\s*日?\s*$", s or "")
    if not m:
        return None
    y, pm = int(page_date[:4]), int(page_date[5:7])
    mo, dd = int(m.group(1)), int(m.group(2))
    try:
        return datetime.date(y - 1 if mo > pm + 1 else y, mo, dd).isoformat()
    except ValueError:
        return None


def border_rows(p, page_date, ports, doa):
    """ตารางย้อนหลังรายวันในส่วนด่าน -> ports[date] (ตู้ผ่านด่านบกจีน) / doa[date] (ไทยส่งออกไปจีน)
    หน้าใหม่กว่าเขียนทับวันเดียวกัน (ตัวเลขที่แก้ล่าสุด)"""
    for t in p["tables"]:
        h = t["head"]
        if "口岸" not in t["section"] or not h or "日期" not in h[0]:
            continue
        col = {c: i for i, c in enumerate(h)}
        for r in t["rows"]:
            if len(r) != len(h):
                continue
            d = row_date(r[0], page_date)
            if not d:
                continue
            src = {"page_date": page_date, "table_id": f"{page_date}#{t['tno']:02d}"}
            if "越南A" in col:                                   # 日期|越南A|越南B|泰国A|泰越A合计|...
                a, b, th = cnt(r[col["越南A"]]), cnt(r[col["越南B"]]), cnt(r[col.get("泰国A", -1)] if "泰国A" in col else "")
                vs = [x[0] for x in (a, b) if x]
                if vs:
                    ports[d] = {**src, "vn_lo": min(vs), "vn_hi": max(vs), "th": th[0] if th else None}
            elif len(h) >= 3 and "越南榴莲放行" in h[1] and "泰国榴莲放行" in h[2]:   # 日期|越南榴莲放行(数据)|泰国榴莲放行(数据)|...
                vn, th = cnt(r[1]), cnt(r[2])
                if vn:
                    ports[d] = {**src, "vn_lo": vn[0], "vn_hi": vn[1], "th": th[0] if th else None}
            elif "对华出口量（吨）" in col:                        # 日期|对华出口量（吨）|批次
                w, n = cnt(r[col["对华出口量（吨）"]]), cnt(r[col.get("批次", 0)])
                if w:
                    doa[d] = {**src, "tons": w[0], "lots": n[0] if n else None, "value_mthb": (doa.get(d) or {}).get("value_mthb")}
            elif "重量（吨）" in col and "批次" in col and "货值（百万泰铢）" in col:   # 日期|批次|重量（吨）|货值（百万泰铢）
                w, n, v = cnt(r[col["重量（吨）"]]), cnt(r[col["批次"]]), cnt(r[col["货值（百万泰铢）"]])
                if w:
                    doa[d] = {**src, "tons": w[0], "lots": n[0] if n else None, "value_mthb": v[0] if v else None}


def dedup(rows, keys):
    seen, out = set(), []
    for r in rows:
        k = tuple(r[k] for k in keys)
        if k in seen:
            continue
        seen.add(k)
        out.append(r)
    return out


def write_csv(path, rows):
    """เขียนไฟล์ชั่วคราวก่อนแล้วค่อยสลับ — dashboard ไม่เจอไฟล์ครึ่ง ๆ ระหว่างที่ task รัน"""
    if not rows:
        return
    with open(path + ".tmp", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    os.replace(path + ".tmp", path)


def add_fx(mkt, ovn, rates):
    """เพิ่มคอลัมน์บาท/USD ต่อ กก. ตามอัตราของ report_date (ECB หยวน->บาท/USD, currency-api หยวน->ด่อง)"""
    for r in mkt:
        x = rates.get(r["report_date"])
        y = r["yuan_per_kg"]
        r["fx_thb_per_cny"] = x["THB"] if x else None
        r["fx_usd_per_cny"] = x["USD"] if x else None
        r["thb_per_kg"] = round(y * x["THB"], 2) if x and y else None
        r["usd_per_kg"] = round(y * x["USD"], 3) if x and y else None
    for r in ovn:
        x = rates.get(r["report_date"])
        cny = r["mid"] * 1000 / x["VND"] if x and x["VND"] and r["mid"] is not None else None
        r["fx_vnd_per_cny"] = x["VND"] if x else None
        r["mid_cny_per_kg"] = round(cny, 2) if cny else None
        r["mid_thb_per_kg"] = round(cny * x["THB"], 2) if cny else None
        r["mid_usd_per_kg"] = round(cny * x["USD"], 3) if cny else None


def series(rows, key, val="yuan_per_kg"):
    """{key: {date: median}} จากแถวที่ use_in_stats"""
    b = defaultdict(lambda: defaultdict(list))
    for r in rows:
        if r["use_in_stats"] and r[val] is not None:
            b[key(r)][r["report_date"]].append(r[val])
    return {k: {d: {"med": round(statistics.median(v), 2), "min": min(v), "max": max(v), "n": len(v)}
                for d, v in sorted(dd.items())} for k, dd in b.items()}


def main():
    os.makedirs(OUT, exist_ok=True)
    files = sorted(f for f in os.listdir(RAW) if f.endswith(".html"))
    long, tabs, mkt, ovn, ncell = [], [], [], [], 0
    ports, doa = {}, {}
    for f in files:
        d = f[:10]
        p = parse(open(os.path.join(RAW, f), encoding="utf-8").read())
        subs = {s["section"]: s["sub"] for s in p["sections"]}
        for t in p["tables"]:
            m = DATE.search(subs.get(t["section"], ""))
            tid = f"{d}#{t['tno']:02d}"
            ncell += sum(len(r) for r in t["rows"])
            tabs.append({"table_id": tid, "page_date": d, "report_date": m.group(1) if m else "",
                         "section": t["section"], "table_no": t["tno"], "title": t["title"], "intro": t["intro"],
                         "header": " | ".join(t["head"]), "n_rows": len(t["rows"]),
                         "n_cols": max([len(t["head"])] + [len(r) for r in t["rows"]])})
            for ri, r in enumerate(t["rows"], 1):
                for ci, v in enumerate(r, 1):
                    long.append({"table_id": tid, "page_date": d, "row_no": ri, "col_no": ci,
                                 "col_name": t["head"][ci - 1] if ci <= len(t["head"]) else f"c{ci}", "value": v})
        mkt += market_rows(p, d)
        border_rows(p, d, ports, doa)
        ovn += origin_vn_rows(p, d)
    n_mkt_all = len(mkt)
    mkt = dedup(mkt, ["report_date", "variety", "market_raw", "spec_raw", "price_raw", "spec", "kind", "value_raw"])
    ovn = dedup(ovn, ["report_date", "region_label", "grade", "value_raw"])

    assert len(long) == ncell, (len(long), ncell)
    rates = fx.table()
    add_fx(mkt, ovn, rates)
    write_csv(os.path.join(OUT, "all_tables.csv"), tabs)
    write_csv(os.path.join(OUT, "all_cells.csv"), long)
    write_csv(os.path.join(OUT, "market_prices.csv"), mkt)
    write_csv(os.path.join(OUT, "origin_vn.csv"), ovn)
    port_rows = [{"date": d, **v} for d, v in sorted(ports.items())]
    doa_rows = [{"date": d, **v} for d, v in sorted(doa.items())]
    write_csv(os.path.join(OUT, "border_containers.csv"), port_rows)
    write_csv(os.path.join(OUT, "thai_doa_export.csv"), doa_rows)
    db = os.path.join(OUT, "durian.sqlite")
    if os.path.exists(db + ".tmp"):
        os.remove(db + ".tmp")
    con = sqlite3.connect(db + ".tmp")
    for name, rows in (("all_tables", tabs), ("all_cells", long), ("market_prices", mkt), ("origin_vn", ovn),
                       ("border_containers", port_rows), ("thai_doa_export", doa_rows)):
        cols = list(rows[0].keys())
        con.execute(f"CREATE TABLE {name} ({', '.join(cols)})")
        con.executemany(f"INSERT INTO {name} VALUES ({', '.join('?' * len(cols))})",
                        [tuple(r[c] for c in cols) for r in rows])
    con.commit()
    con.close()
    os.replace(db + ".tmp", db)

    used = [r for r in mkt if r["use_in_stats"]]
    dash = {
        "built": __import__("time").strftime("%Y-%m-%d %H:%M"),
        "pages": [f[:10] for f in files],
        "counts": {"pages": len(files), "tables": len(tabs), "cells": len(long), "market_rows": len(mkt), "market_used": len(used),
                   "origin_rows": len(ovn), "origin_used": sum(r["use_in_stats"] for r in ovn)},
        "market_series": {"|".join(k): v for k, v in series(mkt, lambda r: (r["variety"], r["grade"] or "?", "ทั้งหมด")).items()},
        "market_city": {"|".join(k): v for k, v in series(mkt, lambda r: (r["variety"], r["grade"] or "?", r["city"])).items()},
        "origin_series": {"|".join(k): v for k, v in series([r for r in ovn if r["variety"] == "越南金枕"], lambda r: (r["region"], r["grade"]), "mid").items()},
        "fx": {d: rates[d] for d in sorted({r["report_date"] for r in mkt + ovn}) if d in rates},
        "ports": ports,
        "doa": doa,
        "market_rows": mkt,
        "origin_rows": ovn,
    }
    fn = os.path.join(OUT, "dashboard.json")
    with open(fn + ".tmp", "w", encoding="utf-8") as f:
        json.dump(dash, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(fn + ".tmp", fn)
    print(f"หน้า {len(files)} · ตาราง {len(tabs):,} · เซลล์ {len(long):,}")
    print(f"ราคาตลาด: {len(mkt):,} รายการ (ก่อนตัดซ้ำ {n_mkt_all:,}) · ใช้ทำสถิติได้ {len(used):,} "
          f"({len(used) / max(len(mkt), 1):.0%})")
    print(f"ราคาสวนเวียดนาม: {len(ovn):,} รายการ · ใช้ได้ {dash['counts']['origin_used']:,}")
    if ports:
        print(f"ตู้ผ่านด่านบก: {len(ports)} วัน {min(ports)} → {max(ports)} · ไทยส่งออก DOA: {len(doa)} วัน "
              f"{min(doa) if doa else '-'} → {max(doa) if doa else '-'}")
    miss = sorted({r["report_date"] for r in mkt + ovn} - set(rates))
    print(f"อัตราแลกเปลี่ยน: ครบ {len(dash['fx'])} วัน" + (f" · ขาด {len(miss)} วัน {miss[:5]}" if miss else ""))
    print(f"วันที่รายงาน (ตลาด): {len({r['report_date'] for r in mkt})} วัน "
          f"{min(r['report_date'] for r in mkt)} → {max(r['report_date'] for r in mkt)}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
