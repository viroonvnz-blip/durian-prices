"""data/ -> site/ (เว็บ static สำหรับ GitHub Pages)
  site/index.html  = dashboard.html (โหลด data.json, ไม่มีปุ่มอัปเดตเพราะไม่มี api)
  site/data.json   = data/dashboard.json
  site/data/*      = CSV + SQLite ให้ดาวน์โหลด
usage: python make_site.py
"""
import os, sys, shutil

HERE = os.path.dirname(os.path.abspath(__file__))
DATA, SITE = os.path.join(HERE, "data"), os.path.join(HERE, "site")
FILES = ["hist_moc.csv", "hist_xinfadi.csv", "hist_vn.csv", "hist_export.csv", "market_prices.csv", "origin_vn.csv", "border_containers.csv", "thai_doa_export.csv", "all_tables.csv", "all_cells.csv", "durian.sqlite"]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if os.path.exists(SITE):
        shutil.rmtree(SITE)
    os.makedirs(os.path.join(SITE, "data"))
    shutil.copy(os.path.join(HERE, "dashboard.html"), os.path.join(SITE, "index.html"))
    shutil.copy(os.path.join(DATA, "dashboard.json"), os.path.join(SITE, "data.json"))
    if os.path.exists(os.path.join(DATA, "history.json")):
        shutil.copy(os.path.join(DATA, "history.json"), os.path.join(SITE, "history.json"))
    for f in FILES:
        if os.path.exists(os.path.join(DATA, f)):
            shutil.copy(os.path.join(DATA, f), os.path.join(SITE, "data", f))
    open(os.path.join(SITE, ".nojekyll"), "w").close()
    total = sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(SITE) for f in fs)
    print(f"site/: {2 + len(FILES)} ไฟล์ · {total / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
