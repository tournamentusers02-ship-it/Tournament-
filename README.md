
# TournamentHub – Advanced (Flask)

Features:
- Tournaments list & registration
- Coins system (manual approval via admin)
- Payment methods: Easypaisa, JazzCash, UPaisa (numbers configurable via env vars)
- 12-hour pending countdown
- Admin panel to approve payments & set Room IDs

## Run locally
```bash
pip install -r requirements.txt
python app.py
```
Open: http://127.0.0.1:5000

## Environment Variables (optional)
- `ADMIN_PASSWORD` (default: admin123)
- `SECRET_KEY` (session security)
- `PAY_EASYPaisa`, `PAY_JAZZCASH`, `PAY_UPAISA`
- `PENDING_WINDOW_HOURS` (default: 12)

## Deploy (Railway/Heroku/Render)
- Build: `pip install -r requirements.txt`
- Start: `gunicorn app:app`
