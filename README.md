# ราคาทุเรียน (xiaoju365 durian-daily)

- หน้าเว็บสาธารณะ: https://viroonvnz-blip.github.io/durian-prices/
- repo: https://github.com/viroonvnz-blip/durian-prices · GitHub Actions `scrape-and-publish` ดึงข้อมูลทุก 6 ชม. (07:05 13:05 19:05 01:05 เวลาไทย) commit `raw/` กลับเข้า repo แล้ว deploy Pages · สั่งรันทันที: `gh workflow run scrape-and-publish`
- เครื่องนี้มี Task Scheduler `DurianScraper` ดึงสำรองอีกชุด (ข้อมูลอยู่ในเครื่อง) · ก่อนแก้โค้ดแล้ว push ให้ `git stash; git pull --rebase; git stash pop` ก่อน เพราะ Actions commit `raw/` เข้า repo ทุกครั้งที่มีวันใหม่

ตั้งค่าก่อนรันทุกครั้ง: `$env:PYTHONIOENCODING='utf-8'`

| คำสั่ง | ทำอะไร |
|---|---|
| `python dashboard.py` | เปิด dashboard ที่ http://127.0.0.1:8795 (สลับสกุลเงิน บาท / USD / ต้นฉบับได้ · ไม่ให้เปิดเบราว์เซอร์ใช้ `--no-open`) |
| `python update.py` | อัปเดต 1 รอบ: fetch → fx → build (มีล็อก ไม่รันซ้อนกัน) เป็นตัวเดียวกับที่ task และปุ่ม "อัปเดตตอนนี้" ใช้ |
| `python fetch.py` | ดึงหน้าใหม่จาก sitemap เก็บลง `raw/` (ข้ามวันที่มีแล้ว ยกเว้น 2 วันล่าสุด) · `--force` = ดึงใหม่ทั้งหมด |
| `python fx.py` | ดึงอัตราแลกเปลี่ยนรายวันเก็บใน `raw/fx/`: หยวน→บาท/USD จาก ECB (frankfurter) และหยวน→ด่อง จาก currency-api |
| `python build.py` | สร้างไฟล์ใน `data/` ใหม่ทั้งหมดจาก `raw/` (~2 วินาที) |

ดึงอัตโนมัติ: Task Scheduler **DurianScraper** (SYSTEM) รัน `run_update.cmd` ทุก 6 ชม. เวลา 00:05 06:05 12:05 18:05 ถ้าเครื่องปิดอยู่ตอนถึงรอบ จะรันทันทีที่เปิดเครื่อง log อยู่ใน `logs_update.txt` / `logs_update.err`
- ติดตั้งใหม่: `powershell -ExecutionPolicy Bypass -File install_task.ps1` (ต้องเป็น Administrator)
- ดูสถานะ: `Get-ScheduledTask DurianScraper | Get-ScheduledTaskInfo`
- ลบ: `Unregister-ScheduledTask -TaskName DurianScraper -Confirm:$false`

เปิด dashboard ค้างไว้แบบไม่ผูกกับหน้าต่างใด (ปิด terminal หรือ Claude แล้วยังรันอยู่) log อยู่ใน `dashboard.log` / `dashboard.err`
```
$env:PYTHONIOENCODING='utf-8'; Start-Process python -ArgumentList '-u','dashboard.py','--no-open' -WindowStyle Hidden -RedirectStandardOutput dashboard.log -RedirectStandardError dashboard.err
```
หยุด (หา PID จากพอร์ต เพราะ dashboard ตัวอื่นในเครื่องก็ชื่อ `*_dashboard.py` เหมือนกัน):
```
Stop-Process -Id (Get-NetTCPConnection -LocalPort 8795 -State Listen).OwningProcess
```

ไฟล์ใน `data/`
- `market_prices.csv`: ราคาขายส่งในตลาดจีน แยกเป็นรายการ มี low/high/mid, กก./กล่อง, หยวน/กก., `thb_per_kg`, `usd_per_kg` และ `use_in_stats`
- `origin_vn.csv`: ราคาหน้าสวนเวียดนาม (พันด่อง/กก.) แยกตามจังหวัดและเกรด พร้อม `mid_cny/thb/usd_per_kg`
- สกุลเงินแปลงด้วยอัตราของ `report_date` แต่ละวัน (วันหยุดใช้อัตราวันทำการก่อนหน้า) อัตราที่ใช้มีอยู่ในคอลัมน์ `fx_*`
- `border_containers.csv`: ตู้ทุเรียนผ่านด่านบกเข้าจีนรายวัน (เวียดนาม: ช่วงจาก 2 แหล่ง A/B, ไทย) ย้อนถึง 2026-10-01 จากตารางย้อนหลังในรายงาน
- `thai_doa_export.csv`: ไทยส่งออกทุเรียนไปจีนรายวัน (ตัน, ล็อต, มูลค่าล้านบาท) ตามข้อมูล DOA ย้อนถึง 2026-09-23
- `all_tables.csv` + `all_cells.csv`: ทุกตารางทุกเซลล์แบบดิบ เชื่อมกันด้วย `table_id`
- `durian.sqlite`: เก็บทุกตารางข้างบน

ข้อควรรู้
- ทำสถิติด้วย `report_date` เพราะหน้าเว็บหลายวันแสดงรายงานซ้ำของวันก่อน และได้ตัดรายการซ้ำออกแล้ว
- เว็บมีข้อมูลแค่ 2026-10-13 เป็นต้นไป วันก่อนหน้านั้นได้ 404
- การ์ดราคาตลาดของเว็บหยุดอัปเดตที่รายงาน 2026-11-24 ข้อมูลตลาดที่ใหม่กว่านั้นอยู่ในส่วน "品牌报价清单" ซึ่งเก็บไว้ใน `all_cells.csv` แต่ยังไม่ได้แปลงเป็นตัวเลข
