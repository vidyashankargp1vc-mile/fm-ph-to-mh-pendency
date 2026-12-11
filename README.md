# Dispatch Breach Control Tower

Commit a new `data/Dispatch_Breach_YYYY-MM-DD.zip` → GitHub Actions rebuilds → dashboard updates.

## Setup (once)
1. Push this folder to a GitHub repo (branch `main`).
2. Settings → Pages → Source: **GitHub Actions**.
3. From then on: add/replace a zip in `data/`, commit, push. Each zip = one report date (date taken from filename); the date dropdown and trend chart grow automatically.

## Local preview
```
pip install -r requirements.txt
python build.py
python -m http.server -d docs 8000   # open http://localhost:8000
```

## Logic (config.json)
- Duplicate `tracking_id`s removed (first kept).
- Delay h = `mp_dispatched_to_tc_date_time` (or snapshot time if undispatched) − `Dispatch_Cut_Off`.
- Snapshot = latest dispatch timestamp in file (`"snapshot": "auto"`) or set a fixed `"YYYY-MM-DD HH:MM"`.
- Pending = `TID_Not_Dispatched`; Late = dispatched post cut-off; Lost = `TID_Marked_Lost`.
- `bucket_edges_hours` (integers) controls the age columns, e.g. `[24,72,120]` for 1/3/5-day style.
- Tables have **CSV** and **Copy for mail** (paste straight into Outlook/Gmail).
