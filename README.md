# DocumentTrack (ZPPSU)

Implementation of the DocumentTrack SRS v1.0: phases 1-3 of the roadmap (foundation, core lifecycle, routing/approval)
plus the reporting summary. Django + DRF backend, React + TypeScript + Vite frontend.

## First run (needs internet for package install)
```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export DJANGO_DEBUG=1
python manage.py makemigrations accounts directory documents   # migrations are NOT pre-generated; commit the result
python manage.py migrate
python manage.py seed_directory --activate --demo-users 'ChangeMe-Staging-2026'   # dev/staging only
python manage.py test                                              # 10 lifecycle/security tests
python manage.py runserver

cd ../frontend && npm install && npm run dev     # http://localhost:5173 (proxies /api to :8000)
```
Demo logins (password you chose): `receiving`, `staff`, `approver`, `registrar`, `admin`, `super`.
Emails print to the server console in dev (the verification code is there).

## Try the flow
1. `/submit` as a public user, enter the code from the console.
2. Sign in as `receiving`, open the document, Register (tracking number is issued here only), Route to Accounting.
3. Sign in as `staff` (Accounting): Confirm receipt, Start processing, Submit for review.
4. Sign in as `approver`: Approve / Request revision / Reject. Then `staff` completes, `receiving` archives.
5. `/track` with the tracking number + submitter email.

## Staging (Render + Neon + R2)
`render.yaml` defines `documenttrack-staging-api` and `documenttrack-staging-web` (same-origin `/api` rewrite).
Set `DATABASE_URL` (Neon, `?sslmode=require`), `R2_*`, and SMTP variables in Render. Production = separate services and database.

## Design decisions
- All status changes go through `apps/documents/services.py`; views never set status. Permissions are checked there.
- Tracking numbers (`DT-YYYY-NNNNNN`) are issued once, at registration, under a row lock.
- Routing needs explicit receipt by a member of the destination office.
- Public tracking needs number + matching email, returns a whitelisted shape (`public_view`), and never confirms which field was wrong.
- Audit log is append-only (model and admin); covers login, view, download, every transition, custody.
- Physical custody (`physical_location`) is separate from workflow status.

## Not built yet (per the SRS roadmap)
Notifications beyond email, deadline escalation jobs, QR codes, PDF/CSV/XLSX exports, bulk import, OCR, AI, e-signature, MFA,
admin UI for users/offices (Django admin is used), Tailwind/shadcn UI layer (plain CSS used), malware scanning (hook in `validate_upload`).
Open items from slide 16 (office names, retention periods, confidentiality policy, deadlines) are placeholders: offices seed as inactive/unvalidated,
`RETENTION_REVIEW_YEARS` defaults to 5.
