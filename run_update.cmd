@echo off
rem Started by the "DurianScraper" scheduled task every 6 h: fetch -> fx -> build (update.py holds a lock against overlapping runs).
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
"C:\Users\Administrator\AppData\Local\Programs\Python\Python313\python.exe" -u update.py >> logs_update.txt 2>> logs_update.err
