# JanSahayak AI

Helps citizens find government schemes and services, check likely eligibility and follow official application steps, with an official source behind every answer. Maharashtra-first, in English, Hindi and Marathi.

JanSahayak gives guidance only. Government departments decide eligibility, applications and benefits.

It started as the first vertical slice from the implementation guide (section 20), one path from an official PDF to a cited answer and a deterministic eligibility check, and has since grown the reviewer tools and release-2 features around it. See [docs/STATUS.md](docs/STATUS.md) for what exists and what doesn't yet.

## Layout

```text
backend/     FastAPI + LangGraph + SQLAlchemy (SQLite for dev, PostgreSQL for shared use)
  app/agents/          graph.py, state.py, nodes/ (classify, retrieve, checklist, eligibility, compose+verify)
  app/services/        sources/ (manifest, PDF parse + OCR, chunk, register/review, summaries,
                                 checklists, change detection)
                       retrieval/ (BM25, glossary for en/hi/mr, optional vectors, RRF, reranker)
                       eligibility/ (deterministic engine + DB service)
                       auth/ (passwords, sessions, two-factor, OpenID Connect), email/, notify.py,
                       evaluation.py
  app/core/limits.py   rate limits, request size limits, timeouts
  app/api/routes/      public.py (chat, schemes, compare, checklists, eligibility, feedback),
                       auth.py, admin.py
  migrations/          Alembic migrations (applied automatically at startup)
  tests/               152 tests on synthetic data
frontend/    React + TypeScript + Vite, mobile-first: home, scheme detail, saved, compare, ask (with voice);
             staff screens at #/admin; en/hi/mr
ingestion/   ingest.py: register / preview / review / list sources from the command line
data/        source_manifest/ (TEMPLATE.json), evaluation/ (benchmark format)
scripts/     seed_synthetic_demo.py, manage_users.py, evaluate.py, check_sources.py, notify_reviewers.py,\n             make_vapid_keys.py
```

## Setup

### What you need

- **Python 3.11** (tested on 3.11.7). 3.12 should work; older versions won't.
- **Node.js 20 or newer** with npm (tested on Node 22).
- **Git.**
- Optional: **Tesseract** for scanned PDFs, **Redis** if you run several servers, **PostgreSQL** for shared use. None are needed to try the app.

### 1. Get the code

```bash
git clone https://github.com/sakshijadhav2005/JanSahayak-AI.git
cd JanSahayak-AI
```

### 2. Backend

Run these from `backend/`.

Windows (PowerShell):

```powershell
cd backend
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1          # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
pip install -r requirements.txt
Copy-Item .env.example .env
```

macOS / Linux:

```bash
cd backend
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Then, on any system:

```bash
python ../scripts/manage_users.py generate-mfa-key
```

Copy the printed key into `MFA_ENCRYPTION_KEY=` in `backend/.env`. Admins can't sign in without it, so keep a copy somewhere safe: if it's lost, every admin's two-factor setup has to be reset.

The other settings in `.env` already work for local use: SQLite database, no LLM (answers quote the official text), emails printed in the server log. Each setting is explained in [backend/.env.example](backend/.env.example).

Check that everything installed correctly:

```bash
python -m pytest -q
```

All tests should pass (one is skipped unless you point it at a Redis server).

Create your admin account. You'll type a password (12 characters or more) at a hidden prompt:

```bash
python ../scripts/manage_users.py create-admin --email you@department.gov.in --name "Your Name"
```

Optionally load two clearly marked **[SYNTHETIC DEMO]** schemes, so there's something to click through before real documents are added:

```bash
python ../scripts/seed_synthetic_demo.py
```

Start the API, and leave it running:

```bash
python -m uvicorn app.main:app --reload --port 8000
```

The database is created and migrated automatically on first start. `http://localhost:8000/api/v1/health` should answer `{"status":"ok",...}`.

### 3. Frontend

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open **http://localhost:5173**. The dev server passes `/api` requests to the backend on port 8000, so both must be running.

### 4. First sign-in

1. Open **http://localhost:5173/#/admin** and sign in with the admin account you created.
2. Scan the QR code with an authenticator app (Google Authenticator, Microsoft Authenticator or any TOTP app), enter the 6-digit code, and store the 10 recovery codes it shows.
3. Under **People**, add at least one more reviewer. Everything a reviewer writes (summaries, checklists, eligibility rules) needs a *different* person to approve it, so one account alone can't publish anything.

### 5. Try it

With the demo data loaded:

- **Home**: the demo schemes appear as cards. Open one to see its reviewed summary, documents to bring, steps to apply and eligibility check.
- **Ask**: try "What is the income limit for the hostel scheme?" in English, or the same question in Hindi or Marathi. Every answer cites the page it came from; a question the documents don't cover gets "not found" instead of a guess.
- **Staff screens** (`#/admin`): the Overview shows what's waiting for review. **Eligibility rules**, **Checklists** and **Scheme summaries** each let one person write a draft and another approve it beside the cited page text.

### Optional features

All of these are off by default and are set in `backend/.env`; restart the API after changing it.

| Feature | What to set | More |
|---|---|---|
| Plain-language answers from an LLM | `LLM_API_KEY`, `LLM_MODEL` (check the provider's current model names) | Answers are used only if every citation and number checks out; otherwise the app quotes the source |
| Semantic search | `VECTOR_BACKEND=chroma`, `EMBEDDING_MODEL` | Benchmark it on your evaluation questions first |
| Password reset by email | `EMAIL_BACKEND=smtp` and the `SMTP_*` settings | [Password reset by email](#password-reset-by-email) |
| Department single sign-on | `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` | [Sign-in through a department identity provider](#sign-in-through-a-department-identity-provider) |
| Scanned PDFs (OCR) | Install Tesseract and the `eng`, `hin` and `mar` language data, then `OCR_ENABLED=true` (and `OCR_TESSDATA_DIR` if the data is in its own folder) | [Running it for real](#running-it-for-real) |
| Scheme alerts for citizens | `python ../scripts/make_vapid_keys.py`, then `VAPID_PRIVATE_KEY` and `VAPID_SUBJECT` | Needs HTTPS outside localhost |
| Shared rate limits | `pip install "redis>=5.2"`, then `RATE_LIMIT_REDIS_URL` | Only needed with several workers or servers |
| PostgreSQL | `pip install "psycopg[binary]>=3.2"`, then `DATABASE_URL=postgresql+psycopg://...` | Use for anything shared |

### Troubleshooting

- **`Activate.ps1 cannot be loaded`** (Windows): run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, then activate again.
- **Admin sign-in fails with "Two-factor sign-in isn't configured on this server"**: `MFA_ENCRYPTION_KEY` is empty or changed. Set it and restart the API.
- **The app shows "Couldn't reach JanSahayak"**: the backend isn't running on port 8000, or it stopped with an error. Check its terminal.
- **Locked out after five wrong passwords**: wait 15 minutes, or run `python ../scripts/manage_users.py reset-password --email ...`.
- **Lost the authenticator and recovery codes**: another admin uses **Reset two-factor** under People, or run `python ../scripts/manage_users.py reset-2fa --email ...` on the server.
- **"Too many requests"**: the rate limits apply locally too. Wait the number of seconds shown, or set `RATE_LIMIT_ENABLED=false` while developing.
- **Password reset emails don't arrive locally**: with `EMAIL_BACKEND=console` they're printed in the API's terminal instead of being sent.
- **Port 8000 or 5173 is busy**: start uvicorn with another `--port` and change the proxy target in `frontend/vite.config.ts`, or run `npm run dev -- --port 5174`.

## How answers are written

Without `LLM_API_KEY`, answers are **extractive**: they quote the matching official text with its page reference. With a key and model set, the LLM writes a plain-language answer, which is used only if it passes the verifier: every citation must be valid and every number must appear in the cited evidence. Otherwise the app falls back to the extractive answer.

## Staff accounts

Citizens never need an account. Reviewers and admins sign in at **`/#/admin`**.

- There are no default accounts. Create the first admin with `scripts/manage_users.py create-admin`; the password is typed at a hidden prompt.
- Admins add people under **People**. The app generates a temporary password to hand over in person, and the new person must replace it at first sign-in.
- **Reviewer** accounts can register and review sources, rules and summaries. **Admin** accounts can also add people, change roles, reset passwords and deactivate accounts. Deactivating someone signs them out immediately.
- Sessions are HTTP-only, SameSite=Strict cookies (Secure outside `APP_ENV=development`) that last `SESSION_HOURS`. Every change request also needs the session's CSRF token.
- Five wrong passwords lock an account for 15 minutes. An admin can unlock it by resetting the password, or on the server: `manage_users.py reset-password --email ...`.

### Password reset by email

- **Forgot your password?** on the sign-in page emails a link to choose a new password. The link works once, runs out after `PASSWORD_RESET_MINUTES` (30), and only the newest link works. Each account can ask at most 3 times an hour.
- Admins can also send someone a link from **People** with **Email reset link**. The person's password stays as it is until they use the link. The same limits apply, and the admin is told plainly if a link can't be sent (account deactivated, or 3 links already sent this hour). **Give temporary password** is still there for when email isn't an option.
- The sign-in page gives the same answer whether or not the email has an account, and the email is sent after the response.
- A reset signs the person out on every device, and doesn't sign them in. **It doesn't turn off two-factor sign-in or lift a lockout**, so someone who gets into a staff mailbox still can't get into an admin account.
- After any password change, the person gets an email saying so. Changing a password, or an admin resetting or deactivating the account, cancels any links that are still out.
- The token is in the link's `#` part, which browsers never send to a server, so it doesn't end up in access logs. The page takes it out of the address bar as soon as it opens.
- Set it up in `.env`:
  - `EMAIL_BACKEND=smtp`, with `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY` (`starttls` or `ssl`), `SMTP_USERNAME`, `SMTP_PASSWORD` and `EMAIL_FROM`. Use a mail account made for this app.
  - `PUBLIC_BASE_URL` set to the address staff open the app at; it must be https outside development. Links are never built from the request's Host header.
  - `EMAIL_BACKEND=console` prints emails in the server log instead of sending them, and only works with `APP_ENV=development`.
  - `EMAIL_BACKEND=none` turns the feature off, and the sign-in page goes back to "Ask an admin to reset it."

### Two-factor sign-in

- **Admins must use two-factor sign-in.** At their first sign-in an admin scans a QR code with an authenticator app (Google Authenticator, Microsoft Authenticator, or any TOTP app). They can't do anything else until it's on. Reviewers can turn it on under **Security**, and once it's on it's checked at every sign-in.
- Setup shows 10 single-use recovery codes once. **Security** shows how many are left and can make a new set.
- Until the code is entered, the session can't reach any admin API. Five wrong codes lock the account for 15 minutes and sign it out everywhere. A code can't be used twice.
- Lost phone and no recovery codes: another admin uses **Reset two-factor** on the People screen, or on the server run `manage_users.py reset-2fa --email ...`. An admin can't reset their own.
- Secrets are stored encrypted (AES-GCM) under `MFA_ENCRYPTION_KEY`. Without that key, two-factor setup and sign-in return 503, so admins can't sign in. Keep the key in a secret manager with a backup: if you lose or change it, every two-factor setup has to be reset.
- Every action in the audit log carries the user's account id.

### Sign-in through a department identity provider

Any OpenID Connect provider works, such as a state or department single sign-on, Keycloak or Azure AD. Set `OIDC_ISSUER`, `OIDC_CLIENT_ID` and, for a confidential client, `OIDC_CLIENT_SECRET`. Register `PUBLIC_BASE_URL/api/v1/auth/oidc/callback` as the redirect address at the provider. The sign-in page then shows `OIDC_BUTTON_LABEL`.

- **Accounts:** only people who already have an active staff account here, matched by email, can sign in. The provider never creates accounts.
- **Two-factor:** admins still enter this app's own two-factor code. Set `OIDC_TRUST_IDP_MFA=true` to accept the provider's multi-factor instead. It's accepted only when the token's `amr` claim says a second factor was used.
- **Password sign-in:** `PASSWORD_LOGIN_ENABLED=false` turns it off once everyone uses the provider.
- **What's checked:** the flow uses PKCE, and a login attempt is single-use and tied to the browser that started it. The ID token's signature, issuer, audience, expiry and nonce are all verified.

## Running it for real

- **Database migrations:** run automatically at startup. After changing `app/db/models.py`, run `alembic revision --autogenerate -m "what changed"` in `backend/`, then read the file before committing. A database created before migrations existed is matched to the migration it fits and upgraded from there.
- **Rate limits** (per client address, per process):
  - Chat: 20 a minute.
  - Sign-in: 30 per 15 minutes.
  - Password reset: 10 an hour.
  - Everything else: 300 a minute.
  - Request bodies are capped (64 KB for JSON), and slow requests are cut off after `REQUEST_TIMEOUT_S`.
  - With several workers or servers, set `RATE_LIMIT_REDIS_URL` (for example `redis://localhost:6379/0`, and `pip install "redis>=5.2"`) so they share one count; otherwise each process counts on its own. If Redis goes down, each process falls back to its own count until Redis is back. Behind a proxy, set `TRUSTED_PROXIES` to the number of proxies so the real client address is used.
- **Scheme alerts (optional):** run `python ../scripts/make_vapid_keys.py`, put the private key in `VAPID_PRIVATE_KEY` (a secret) and a `mailto:` contact in `VAPID_SUBJECT`. Scheme pages then show "Tell me when this changes". The browser gives the server an anonymous push address, with no name or number. Followers are told when a source, summary, checklist or rule for that scheme is approved. Browsers only allow this over HTTPS (or on localhost), and not in private windows.
- **Daily jobs** (cron or Task Scheduler, from `backend/`):
  - `python ../scripts/check_sources.py` re-downloads every approved source from its official address. When the file has changed, it saves the new file, shows the change on the staff Overview and emails admins. The app keeps citing the approved version until the new one is registered and reviewed.
  - `python ../scripts/notify_reviewers.py` emails each staff member what's waiting for their review.
- **OCR for scanned PDFs:** scanned pages are read by Tesseract and listed on the source, so reviewers check them against the scan.
  1. Install Tesseract. On Windows: `winget install UB-Mannheim.TesseractOCR`. On Ubuntu: `sudo apt install tesseract-ocr tesseract-ocr-hin tesseract-ocr-mar` (then skip step 2).
  2. The Windows installer only includes English. Download `eng.traineddata`, `hin.traineddata` and `mar.traineddata` from [tesseract-ocr/tessdata_best](https://github.com/tesseract-ocr/tessdata_best) into a folder you can write to, such as `%LOCALAPPDATA%\JanSahayak\tessdata`.
  3. In `backend/.env`: `OCR_ENABLED=true` and `OCR_TESSDATA_DIR=` that folder. Set `OCR_TESSERACT_CMD` only if `tesseract` isn't on PATH or in `C:\Program Files\Tesseract-OCR`.
  4. Check it: `OCR_TESSDATA_DIR=<folder> python -m pytest tests/test_ocr_tesseract.py` reads a scanned page in English, Hindi and Marathi. If something is missing, the app says what when you register a source, instead of failing halfway through.
- **Evaluation:** `python ../scripts/evaluate.py ../data/evaluation/questions.jsonl` reports source and page recall, abstention accuracy and citation precision. Add `--sweep` to calibrate the abstention thresholds, and `--min-accuracy 0.9` to gate a deploy.

## Adding a real official document

1. Create the scheme: `POST /api/v1/admin/schemes` (signed-in session plus `X-CSRF-Token`).
2. Copy `data/source_manifest/TEMPLATE.json`, fill it from the publisher's own document and keep the PDF outside the repo.
3. `python ../ingestion/ingest.py register manifest.json file.pdf --actor <your staff email>` (from `backend/`). The source starts as **pending** and is invisible to citizens.
4. `python ../ingestion/ingest.py preview <document_id>` to check that sections and page numbers look right.
5. A reviewer approves it: `ingest.py review <document_id> approved --actor <reviewer's staff email>`. Approving a new version supersedes the old one.
6. Checklists: under **Checklists** in the staff screens, write the documents to bring or the steps to apply, one item per line with its page (`Income certificate | 3`). Another reviewer approves the checklist before it shows on the scheme page and answers "which documents?" in chat.
7. Eligibility rules: under **Eligibility rules** in the staff screens, choose **Write a rule**. Pick the source and pages, and add each condition (field, comparison, value); the form shows how each one reads. A different reviewer checks the rule beside the cited page text and approves it. A rule can only be approved after its source is approved, and draft rules never produce a "potentially matched" result. To change a rule, write it again under the same rule ID: the new version replaces the old one when approved. (API: `POST /api/v1/admin/rules`, `GET /api/v1/admin/rules/{id}`, `POST /api/v1/admin/rules/{id}/review`.)
8. Card summaries: open **`http://localhost:5173/#/admin`**, sign in, and choose **Write a summary**. A different reviewer opens it from **Waiting for review**, checks it against the cited page text shown beside it, and approves or rejects it. (API equivalents: `POST /api/v1/admin/schemes/{id}/summaries`, `POST /api/v1/admin/summaries/{id}/review`.) Drafts with numbers that aren't on the cited pages are refused, and nobody can approve their own draft. Cards show the summary in the user's language, falling back to English.

## Safety properties the tests enforce

- Pending, rejected, superseded or expired sources are never retrieved.
- Unrelated questions get "not found, please clarify" instead of a guess.
- Citations carry the real PDF page and section.
- Draft rules, missing facts and wrong-type facts never become "potentially matched".
- Nobody can approve their own eligibility rule, checklist or summary.
- Alerts go only to known push services over HTTPS, and stored subscriptions hold no personal details.
- Scheme summaries appear only after review by someone other than the author, only while their source is approved, and only with numbers found on the cited pages.
- LLM answers with invented numbers or invalid citations are discarded.
- Staff routes need a valid, unexpired session, plus a CSRF token for changes. Only admins can manage accounts, and temporary passwords must be changed before anything else.
- Source URLs must be `https://` on `.gov.in` / `.nic.in`.
