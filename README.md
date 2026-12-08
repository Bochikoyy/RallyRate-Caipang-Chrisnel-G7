# RallyRate

Django full-stack pickleball club, open-play matchmaking, match verification, and **1.000–8.000 performance rating** platform. Server-rendered Django templates power the responsive web/mobile interface, **WhiteNoise + Gunicorn** serve the application on **Render**, and **Supabase PostgreSQL** serves as the hosted relational database.

- **Live Deployment:** https://rallyrate-caipang-chrisnel-g7.onrender.com/
- **GitHub Repository:** https://github.com/Bochikoyy/RallyRate-Caipang-Chrisnel-G7

> *Note: Hosted on Render's free tier—if the instance has been idle, the first page load may take ~30–50 seconds to wake up.*

---

## Core Feature & Implemented Modules

### 1. Match Logging, Mutual Score Verification & Dispute Workflow (`apps.matches`)
- **Individual Peer Match Logging (`/matches/new/`):** Logged-in players record Singles or Doubles games (single game or Best-of-3 to 11, win by 2) with full pickleball score, date, court, and roster validation.
- **Mutual Peer Verification (`/matches/<id>/verify/`, `/matches/<id>/edit/`, `/matches/<id>/dispute/`):**
  - Submitted peer matches remain `Pending` (`0.000` rating impact) until an opposing player confirms the result (`0.6x` peer match weight).
  - **Mutual Counter-Edit Protection:** If an opponent edits a pending or disputed peer score, submission ownership flips to the editor, self-confirmation is blocked, and the original recorder is notified to confirm the updated score. Verified peer matches are locked from unilateral edits, and disputed club matches can only be edited/resolved by Club Hosts or Co-hosts.
  - **Delete & Dispute Handling (`/matches/<id>/delete/`):** Submitters can delete their own `Pending` matches; Club Hosts/Co-hosts oversee club matches with automatic chronological rating recalculation.

### 2. Multi-Club Management, Open-Play Sessions & Match Generator (`apps.clubs`)
- **Clubs & Role-Based Access (`/clubs/`, `/clubs/create/`, `/clubs/join/`, `/clubs/<slug>/manage/`):**
  - Any player can create a club (becoming **Host**) or join clubs via the public directory or instant **invite code** (e.g., `RR-PD2TST`).
  - **Hosts** and **Co-hosts** manage club details, member approvals, role promotions, invite code rotation, and club deletion.
- **Open-Play Sessions & Smart Match Generator (`/clubs/<slug>/events/...`):**
  - Hosts and Co-hosts schedule Singles or Doubles sessions with configurable court counts (`1–20`), player caps (`2–128`, with automatic **waitlist** placement and promotion), and matchmaking modes (**Balanced Rating**, **Round Robin**, **Random Shuffle**, or manual custom court pairings) with fair sit-out rotation.
  - **Direct Courtside Host Score Entry:** Hosts record Game 1–3 scores directly on the court board to verify session games (`1.0x` club session weight) and immediately update ratings.

### 3. 1.000–8.000 Performance Rating Engine & Dual Leaderboards (`apps.ratings`, `apps.clubs`)
- **Performance Rating Engine (`apps/ratings/engine.py`):**
  - Separate Doubles and Singles ratings (`1.000–8.000`, starting at `3.000`) evaluating team rating averages, expected win probability, and margin of victory.
  - **0.500 Mismatch Protection:** Favorites winning against opponents rated `>= 0.500` lower receive `0.000` delta to prevent rating inflation, while underdog upsets earn full credit.
  - **Immutable Rating Ledger (`/ratings/history/`):** Stores pre-match, post-match, and delta records in `RatingHistory` with an interactive SVG progression chart and full chronological replay when club matches are updated or deleted.
- **Club & Local Leaderboards (`/leaderboard/`, `/clubs/<slug>/leaderboard/`):**
  - View **Club Standings** (scoped to active members of a specific club) and **Local Standings** (community-wide rankings) across Doubles and Singles.

### 4. Unified Notification System & Standard PD1 Account Flows (`apps.accounts`)
- **In-App Notifications (`/accounts/notifications/`):** Unread badges (desktop **Court Hub** sidebar + mobile topbar bell popover) and filterable inbox alerting players on peer match submissions, score edits, confirmations, disputes, new clubs, membership updates, waitlist promotions, and court matchups.
- **Standard Account Features:** Player Registration (`/accounts/signup/`), Email/Username Login & Logout (`/accounts/login/`, `/accounts/logout/`), Unified Court Hub Dashboard (`/`), and Profile Management (`/accounts/profile/`).

---

## PD3 Hardening Highlights
- **Validation & Error Handling:** Server-side validation on all core forms (`MatchForm`, `EventScoreForm`, `ClubForm`, `ClubEventForm`, `CustomEventMatchForm`, `ProfileForm`), business-rule enforcement (session capacity, future dates, win-by-2 pickleball rules, active-roster-only matchups), flash messages across actions, safe `get_object_or_404` lookups, and custom `404.html`, `500.html`, and `403.html` error pages.
- **Security & Access Control:** `@login_required` on all protected views, view-level role & IDOR checks (outsiders blocked with `403`/`404`, non-managers blocked from editing disputed club matches), CSRF tokens on all POST forms, `@require_POST` on state-changing endpoints, zero raw SQL or `|safe` on user input, and `.env`/platform-only secrets and `DEBUG=False` in production.
- **Data Integrity & Performance:** `on_delete=models.SET_NULL` on creator/submitter foreign keys, model-level validators and choices, `transaction.atomic()` on multi-step writes, PRG redirects, `select_related`/`prefetch_related` query optimizations, and confirmation prompts on destructive/leave actions.

---

## Deployment Steps Followed (Render + Supabase PostgreSQL)

1. **Production Dependencies & Settings (`deploy/production-settings`):**
   - Added `gunicorn` and `whitenoise` to `requirements.txt`.
   - Configured `WhiteNoiseMiddleware`, `STATIC_ROOT = BASE_DIR / 'staticfiles'`, and `CompressedStaticFilesStorage` in `config/settings.py`.
   - Configured `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` (including automatic `RENDER_EXTERNAL_HOSTNAME` support), `SECURE_PROXY_SSL_HEADER`, `SECURE_SSL_REDIRECT`, and secure session/CSRF cookies when `DJANGO_DEBUG=False`.
   - Added an executable `build.sh` script (enforced LF line endings via `.gitattributes`) running `pip install -r requirements.txt`, `python manage.py collectstatic --no-input`, and `python manage.py migrate --no-input`.
2. **Branch Promotion:** Merged `deploy/production-settings` → `develop` (PR #17) and `develop` → `main` (PR #18).
3. **Render Web Service Setup:**
   - Connected the public GitHub repository `Bochikoyy/RallyRate-Caipang-Chrisnel-G7` on **Render** (`Python 3`, `Free` instance, branch `main`).
   - Set **Build Command** to `./build.sh` and **Start Command** to `gunicorn config.wsgi:application`.
   - Configured Render environment variables: `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=False`, `DATABASE_URL` (Supabase IPv4 Session Pooler with `?sslmode=require`), `DJANGO_ALLOWED_HOSTS=.onrender.com`, and `PYTHON_VERSION=3.12.8`.
4. **Live Production Verification:**
   - Confirmed HTTPS access at https://rallyrate-caipang-chrisnel-g7.onrender.com/, WhiteNoise static asset delivery (`/static/css/site.css` HTTP `200`), Supabase PostgreSQL persistence across all roles, and custom `404` page rendering on invalid URLs.

---

## Local Setup

1. Create and activate a Python virtual environment:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
2. Install dependencies:
   ```powershell
   python -m pip install -r requirements.txt
   ```
3. Copy `.env.example` to `.env` and configure `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, and your Supabase PostgreSQL `DATABASE_URL`.
4. Apply database migrations:
   ```powershell
   python manage.py migrate
   ```
5. *(Optional)* Seed evaluation test accounts and sample club/match data:
   ```powershell
   python manage.py seed_test_accounts
   ```
6. Start the development server and open `http://127.0.0.1:8000/`:
   ```powershell
   python manage.py runserver
   ```

## Running Automated Tests

Run the full Django test suite (32 unit, integration, security, and hardening tests across `accounts`, `clubs`, `matches`, and `ratings`):

```powershell
python manage.py test
```

By default, `manage.py test` uses an isolated local SQLite test database so tests run quickly without touching hosted data. To run the test suite against Supabase PostgreSQL instead:

```powershell
$env:USE_POSTGRES_TESTS="true"
python manage.py test --keepdb
```

---

## Evaluation Test Accounts

| Role | Email | Password | Notes |
|---|---|---|---|
| **Club Host** | `host.test@rallyrate.app` | `RallyTest123!` | Host of *Cebu Pickleball Test Club* (`RR-PD2TST`); creates sessions, generates matchups, records court scores |
| **Club Co-host** | `cohost.test@rallyrate.app` | `RallyTest123!` | Co-host of *Cebu Pickleball Test Club*; manages sessions, court pairings, and member approvals |
| **Club Member / Player** | `member.test@rallyrate.app` | `RallyTest123!` | Active club member & casual peer match submitter |
| **Opposing Player** | `opponent.test@rallyrate.app` | `RallyTest123!` | Has a pending singles match from `member.test@rallyrate.app` ready to confirm, edit, or dispute |
