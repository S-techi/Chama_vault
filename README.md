# Chama-Vault (starter)

A single-group Chama platform: monthly savings, merry-go-round, guarantor-backed micro-loans with
maker-checker approval, welfare campaigns, one-member-one-vote governance, minutes, and a
hash-chained audit log. Django REST Framework API + React (Vite) frontend, dark charcoal and orange theme.

> **Status:** this is a starter, not a finished product. The code was written without being executed in the
> environment that produced this zip (no package access there), so run the tests first (step 2 below)
> and expect to fix small things. Migrations are generated on your machine (step 2) so they match your
> installed Django version.

```
chama-vault/
  backend/    Django project (config/) + app (chama/): models, services, API, tests, seed command
  frontend/   React + Vite app (src/pages/*, src/ui.jsx, src/styles.css holds the theme tokens)
```

## 1. Requirements
Python 3.11+, Node 18+, (optional) PostgreSQL 14+. SQLite is used automatically when `DB_NAME` is empty.

## 2. Run the backend
```bash
cd backend
./scripts/dev_setup.sh          # creates .venv, installs deps, copies .env, makemigrations, migrate, runs tests
source .venv/bin/activate
python manage.py seed_demo      # optional demo data (development only)
python manage.py runserver      # http://localhost:8000
```
Manual equivalent: `python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt &&
cp .env.example .env && python manage.py makemigrations chama && python manage.py migrate && python manage.py test chama`.
Commit the generated `chama/migrations/0001_initial.py` afterwards.

**PostgreSQL:** create a database and user, then set `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` in `backend/.env`.

## 3. Run the frontend
```bash
cd frontend
npm install
npm run dev                     # http://localhost:5173 (proxies /api to :8000)
```
Production build: `npm run build`, serve `dist/`, and set `VITE_API_BASE` if the API is on another origin.

## 4. Demo accounts (after `seed_demo`)
Password for all: `ChamaDemo#2026`. Invite code: `DEMO2026`.

| Role | Phone |
|---|---|
| Chairperson (approve, sign loans, bylaws, roles) | 0711000001 |
| Treasurer (finances, loan review) | 0711000002 |
| Secretary (approvals, invite code, minutes, rotation) | 0711000003 |
| Members | 0711000004, 0711000005 |
| Pending sign-up | 0711000099 |

Each demo member has six months of paid savings, so you can try: apply for a loan as Brian, accept the
guarantee as Cheptoo (watch locked savings change), review as Otieno, sign as Wanjiru **and a second signatory**
(`required_signatories` defaults to 2; promote another signatory in Chair and settings, or lower the setting to 1 for a quick test; the borrower can never sign their own loan).

## 5. Start a fresh group (no developer needed)
Use an empty database. Opening the site redirects to `/setup`, where the founder enters the group name and bylaws,
creates the founding account (Chairperson with all permissions) and receives the first invite code. No sample data is created.
The wizard locks itself once a group exists (HTTP 409). Never run `seed_demo` on a real group's database.
After that, officials promote each other in **Chair and settings → Roles and permissions**. Guardrails: no self-promotion,
and the group must always keep one active signatory and one rules manager. Every role change is audited.

## 6. M-Pesa (Daraja)
- **Local dev:** `MPESA_MOCK=1` (default). STK Push is simulated; the payment dialog shows a "Simulate PIN entry" button that
  runs the same callback code path as Safaricom.
- **Sandbox/real:** set `MPESA_MOCK=0`, fill `MPESA_CONSUMER_KEY/SECRET/SHORTCODE/PASSKEY`, expose the backend over HTTPS
  (e.g. ngrok) and set `MPESA_CALLBACK_BASE_URL`. The callback URL is `<base>/api/mpesa/callback/<MPESA_CALLBACK_SECRET>/`.
  Use a long random secret. Set `MPESA_ENV=production` only after Safaricom go-live.
- The callback is idempotent: a repeated `CheckoutRequestID` is acknowledged and ignored, so a retry never double-credits.
- Not included: B2C payouts (merry-go-round and loan disbursement are recorded in the system; paying the money out is manual, with a
  marked hook in `services.sign_loan`), STK status query for lost callbacks, SMS sending.

## 7. Business rules (where to look)
| Rule | File |
|---|---|
| Late penalty (fixed or percent, after due day) | `services.compute_penalty` |
| Savings, locked and available | `services.total_savings / locked_savings / available_savings` |
| Loan limit = savings x multiplier; guarantors cover what the borrower's free savings do not | `services.create_loan` |
| Guarantor lock (row lock + available check inside one transaction) | `services.respond_to_guarantee` |
| Maker-checker: distinct signatories, never the borrower, N signatures activates | `services.sign_loan` |
| Compulsory vs voluntary welfare (voluntary never penalised) | `views.welfare_contribute` |
| One member one vote (unique DB constraint, results hidden until close) | `models.Vote`, `serializers.ProposalSerializer` |
| Append-only, hash-chained audit log + verifier | `models.AuditLog`, `services.verify_audit_chain` |

Permission flags: `can_approve_members`, `can_manage_finances`, `can_sign_disbursements`, `can_manage_bylaws`, `can_publish_minutes`.
Role defaults: Treasurer = finances; Chairperson = approve + sign + bylaws; Secretary = approve + minutes.

## 8. API quick reference
`/api/setup/status/`, `/api/setup/`, `/api/auth/{register,login,refresh,me,change-password,password-reset}/`, `/api/group/`,
`/api/members/…`, `/api/dashboard/`, `/api/contributions/…`, `/api/merry-go-round/…`, `/api/loans/…`, `/api/welfare/…`,
`/api/proposals/…`, `/api/minutes/…`, `/api/statements/{me,group}/` (CSV), `/api/audit/`, `/api/audit/verify/`, `/api/mpesa/…`.

## 9. Production hardening checklist
1. `DJANGO_DEBUG=0`, a long random `DJANGO_SECRET_KEY`, real `DJANGO_ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS` set to your site only.
2. PostgreSQL with backups; run behind HTTPS (the settings enable secure cookies, HSTS and SSL redirect when DEBUG=0). Serve with `gunicorn config.wsgi`.
3. Set `MPESA_MOCK=0`; the mock-complete endpoint then returns 404. Rotate `MPESA_CALLBACK_SECRET`. Consider allow-listing Safaricom IPs at your proxy.
4. Replace the console email backend (`EMAIL_BACKEND`, SMTP settings) so password-reset emails are delivered.
5. Tokens are in `localStorage` for simplicity. For stronger XSS resistance move to httpOnly cookies, add a strict Content-Security-Policy, and shorten token lifetimes.
6. Throttling is enabled on login, sign-up and setup (`DEFAULT_THROTTLE_RATES`); back it with a shared cache (Redis) when running more than one process.
7. Protect the audit trail at the database level: revoke UPDATE/DELETE on `chama_auditlog` from the app's DB role, and run `/api/audit/verify/` on a schedule.
8. Add a scheduled job for monthly reminders and an STK-status reconciliation job for callbacks that never arrived.
9. Review money handling with your group's treasurer and an accountant before holding real funds. This starter is not a licensed financial product.
10. Do not run `seed_demo` in production.

## 10. Tests
`python manage.py test chama` covers phone normalisation, penalties, sign-up approval flow, invite codes, the setup wizard, role guardrails,
loan limits, guarantor locking, self-approval blocking, repayment lock release, idempotent M-Pesa callbacks, voting, minutes permissions and audit tamper detection.
