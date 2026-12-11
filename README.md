# Marck Football Predictions

A Flask + SQLite starter platform with:
- Public free predictions page
- VIP teaser page (VIP picks are not revealed to anonymous visitors)
- Results archive
- Password-protected admin dashboard
- Manual create, edit, publish/unpublish, result status and delete workflows

## Important access-control note
This starter labels predictions as `free` or `vip`. The public home page displays only free picks. The VIP route is a teaser only. It does **not** yet authenticate paying members or process payments. Before selling VIP access, integrate a payment provider and member accounts, then enforce active subscription checks server-side on every VIP endpoint. Never rely on hiding content with CSS or JavaScript.

## Run locally

Python 3.10+ is recommended.

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate

pip install -r requirements.txt
```

Set environment variables. On Windows PowerShell:
```powershell
$env:SECRET_KEY="use-a-long-random-secret"
$env:ADMIN_USERNAME="admin"
$env:ADMIN_PASSWORD="use-a-unique-strong-password"
```

On macOS/Linux:
```bash
export SECRET_KEY="use-a-long-random-secret"
export ADMIN_USERNAME="admin"
export ADMIN_PASSWORD="use-a-unique-strong-password"
```

Initialize the database and admin:
```bash
flask --app app init-db
```

Start:
```bash
python app.py
```

Open http://127.0.0.1:5000. Admin login: http://127.0.0.1:5000/login

## Publish online
Deploy to a Python host (Render, Railway, Fly.io, VPS, etc.). Set `SECRET_KEY`, `ADMIN_USERNAME`, `ADMIN_PASSWORD`, and a persistent `DATABASE_URL`. Use PostgreSQL for production. Set `FLASK_DEBUG=0`, enable HTTPS, configure backups, and do not commit `.env` or database files.

## Prediction workflow
1. Sign in at `/login`.
2. Open Admin Dashboard.
3. Add a prediction and choose Free or VIP.
4. Publish it when ready.
5. After the match, edit the prediction status to Won, Lost or Void.
6. Review the public results archive.

Confidence is an admin-entered estimate, not a guarantee or verified model probability. Keep a transparent record of all picks, including losses, and avoid claims of guaranteed outcomes.

## Next production steps
- Add member registration and verified email.
- Integrate a payment provider suitable for your country and target customers.
- Add server-side VIP entitlement checks.
- Add CSRF protection, rate limiting, audit logs and password reset.
- Migrate to PostgreSQL and add automated backups.
- Add prediction performance metrics (ROI only if odds/stakes are recorded; hit rate by market; sample size).
