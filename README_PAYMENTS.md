# MARCK / GoalScore Oracle — Flutterwave VIP payments

## Implemented
- Member registration and login, while retaining the existing admin login.
- VIP price fixed on the server at **UGX 100,000 for 30 days**.
- Uganda mobile money selection for MTN and Airtel.
- Flutterwave Uganda Mobile Money charge initiation.
- Server-side transaction verification before access is granted.
- Webhook signature check (`verif-hash`) and server-side verification.
- Duplicate callbacks do not extend a subscription twice.
- VIP predictions are only queried for display when the user is an admin or has an active subscription.

## Local setup
1. Back up your existing `instance/marck_predictions.db` before replacing files.
2. Install Python 3.10+ and run `pip install -r requirements.txt`.
3. Copy `.env.example` to `.env` and enter your own values.
4. Run `flask --app app init-db`, then `flask --app app run`.

The app's schema updater adds nullable `email` and `full_name` columns to the existing `user` table, preserving existing user IDs, passwords, roles and predictions. It creates the new payment/subscription tables. `init-db` does not reset an existing admin password or role.

## Flutterwave setup
1. Enable Uganda Mobile Money in your Flutterwave account and initially use test credentials.
2. Set `FLW_SECRET_KEY` to your Flutterwave test secret key.
3. In Flutterwave Dashboard → Settings → Webhooks, add:
   `https://YOUR-APP-DOMAIN/webhooks/flutterwave`
4. Set the webhook secret hash to exactly the same value as `FLW_WEBHOOK_SECRET` in your app environment.
5. Set `BASE_URL` to the deployed HTTPS root URL.

The integration calls `POST https://api.flutterwave.com/v3/charges?type=mobile_money_uganda` and verifies successful transactions using `GET /v3/transactions/{id}/verify`. It checks the unique `tx_ref`, successful status, UGX currency, and minimum amount before activating membership.

## Render deployment
Build command:
```bash
pip install -r requirements.txt
```
Start command:
```bash
flask --app app init-db && gunicorn app:app
```
Set these Render environment variables:
- `SECRET_KEY` — long random secret
- `ADMIN_USERNAME` and `ADMIN_PASSWORD` — your admin login settings
- `DATABASE_URL` — persistent PostgreSQL database URL
- `FLW_SECRET_KEY` — Flutterwave test secret initially
- `FLW_WEBHOOK_SECRET` — same webhook hash configured in Flutterwave
- `BASE_URL` — your Render public HTTPS URL

Use persistent PostgreSQL in production. Render Free's local filesystem is ephemeral; SQLite can be lost after restart/redeploy. Do not point the production app at a new empty database if your existing prediction data is stored in a different database. Back up and migrate that data deliberately.

## Test before going live
- Register a member and verify that VIP picks are hidden before payment.
- Initiate a test payment for each supported network using Flutterwave's current test instructions.
- Verify access is not granted while payment is pending.
- Complete a successful test payment and verify that VIP access becomes active for 30 days.
- Replay the webhook and confirm the expiry does not extend again.
- Confirm an expired/non-subscribed member cannot see VIP picks.

## Security notes
- The uploaded archive included a `.env`; this updated ZIP deliberately excludes it. Rotate the Flask secret and any credentials from that file.
- Never commit `.env`, API keys, database files, or passwords.
- Keep Flutterwave in test mode until the complete test flow works.
- Enable HTTPS and configure database backups.
- Add CSRF protection and rate limiting before public launch. This package is an integration baseline and should be security-reviewed before handling live money.
