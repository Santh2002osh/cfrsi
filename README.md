# CFRSI – Future Ready Skilling and Innovation Portal

A local Flask + SQLite student registration and administration portal built around the supplied CFRSI logo, AI training poster and anniversary artwork.

## Included

- Responsive CFRSI landing page and AI / ML program pages.
- Registration form with server-side validation, duplicate email/mobile protection, PDF resume checks and unique registration IDs.
- Student login and dashboard, with permitted profile edits and announcements.
- Admin login and dashboard with applicant search/filter, status updates, editing, deletion confirmation, CSV export and resume downloads.
- SQLite database automatically initialized on first run.
- Password hashing, session-based access control, CSRF tokens, upload size limits and basic PDF signature validation.
- Optional SMTP confirmation email when SMTP environment variables are configured.

## Requirements

- Python 3.10+
- pip

## Run locally

```bash
# 1. Extract the ZIP and open the project directory
cd cfrsi_portal

# 2. Create and activate a virtual environment
python -m venv .venv
# Windows PowerShell:
.venv\\Scripts\\Activate.ps1
# macOS / Linux:
source .venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Set a strong secret and admin password (recommended)
# macOS / Linux:
export SECRET_KEY="replace-with-a-long-random-secret"
export CFRSI_ADMIN_USER="admin"
export CFRSI_ADMIN_PASSWORD="replace-with-a-strong-password"
# Windows PowerShell:
$env:SECRET_KEY="replace-with-a-long-random-secret"
$env:CFRSI_ADMIN_USER="admin"
$env:CFRSI_ADMIN_PASSWORD="replace-with-a-strong-password"

# 5. Start the application
python app.py
```

Open http://127.0.0.1:5000

The SQLite database is created at `instance/cfrsi.sqlite3` automatically. Uploaded resumes are stored in `uploads/`.

## Initial administrator

If no administrator exists, first startup creates:

- Username: `admin`
- Password: `   !2026`

Set `CFRSI_ADMIN_USER` and `CFRSI_ADMIN_PASSWORD` **before the first run** to create a different initial account. The default is for local evaluation only. Do not expose the default credentials to the internet. For an existing database, change credentials through a database administration procedure or recreate the local database after backing up any records.

## Optional email confirmation

The registration confirmation is always shown on screen. To also send an email, configure:

```bash
export SMTP_HOST="smtp.example.com"
export SMTP_PORT="587"
export SMTP_USER="your-smtp-user"
export SMTP_PASSWORD="your-smtp-password"
export SMTP_FROM="CFRSI Portal <noreply@example.com>"
```

If SMTP is not configured or delivery fails, registration remains successful and the page explains that email delivery is unavailable.

## Database tables

- `students`: personal details and hashed student password.
- `admins`: administrator usernames and hashed passwords.
- `course_batches`: AI and ML batch records and shared eligibility text.
- `registrations`: unique registration ID, selected batch, resume filename and current status.
- `application_status`: status change history.
- `announcements`: all-student or batch-specific notices.

Foreign keys are enabled. A student can have one active registration in this starter implementation. Email and mobile values are unique.

## Program information and source fidelity

The supplied poster states: zero-fee 90-day classroom training, generative AI tools and soft skills, B.Tech/B.Sc eligibility, no coding experience required, three months, 540 learning hours, and post-training job placement assistance. It lists ChatGPT, Claude, GitHub Copilot, Make.com, n8n and ElevenLabs.

The brief requires an ML registration option with identical eligibility. The supplied material does not specify a detailed ML syllabus, so the portal presents ML as a separate pathway without inventing module details. The shared criteria are B.Tech or B.Sc and no prior coding experience required.

The supplied contact details shown in the footer are: 397, 2nd floor, MKN Rd, Alandur, Chennai – 600016; 7904289148.

## Security and production notes

This is a local starter application, not a production-hardened deployment. Before real public use:

1. Set a long random `SECRET_KEY` and strong admin password.
2. Run behind HTTPS and set `COOKIE_SECURE=1`.
3. Use a production WSGI server (for example, Waitress on Windows or Gunicorn on Linux) instead of Flask's development server.
4. Add rate limiting, password reset, audit logging, backup/restore, malware scanning and stricter PDF parsing.
5. Restrict filesystem permissions for `instance/` and `uploads/`; do not serve uploaded files publicly.
6. Review privacy notices, consent wording, data retention and applicable Indian data-protection requirements with the organization.
7. Add an admin password-change workflow before deployment.

## Project layout

```text
cfrsi_portal/
├── app.py
├── requirements.txt
├── README.md
├── instance/                 # SQLite DB is created here
├── uploads/                  # PDF resumes
├── static/
│   ├── css/style.css
│   ├── js/site.js
│   ├── cfrsi-logo.jpg
│   ├── ai-training-poster.jpeg
│   ├── anniversary-30-artwork.jpeg
│   └── cfrsi-branding.jpeg
└── templates/
    ├── base.html
    ├── home.html
    ├── programs.html
    ├── program_detail.html
    ├── register.html
    ├── registration_success.html
    ├── student_login.html
    ├── student_dashboard.html
    ├── admin_login.html
    ├── admin_dashboard.html
    ├── admin_student_detail.html
    ├── admin_announcements.html
    └── error.html
```


## Central CFRSI Library deployment

The library is integrated with the existing student and administrator accounts. Students sign in with the same email/password they already use for the CFRSI portal. No second library account is created.

### Shared database architecture

Run **one central Flask application instance** for all student and admin devices. Every browser connects to that server over the network; clients never open the database file directly. Keep the SQLite file on the central server's persistent local disk (not a shared NFS/SMB folder). SQLite WAL mode and a 30-second busy timeout are enabled for concurrent web requests.

Configure the persistent database location on the server before starting the app:

Linux example:
```bash
export CFRSI_DB_PATH=/var/lib/cfrsi/cfrsi.sqlite3
sudo mkdir -p /var/lib/cfrsi
sudo chown "$USER" /var/lib/cfrsi
export HOST=0.0.0.0
export PORT=5000
python app.py
```

Other computers on the same network open `http://SERVER-LAN-IP:5000`. For internet access, deploy behind HTTPS using a production WSGI server and reverse proxy. Do not expose Flask's development server directly to the public internet.

Back up the complete database file while the application is stopped, or use SQLite's online backup API. Keep resume uploads on persistent server storage too. For high write concurrency or multiple application hosts, migrate to PostgreSQL rather than placing SQLite on a network filesystem.

### Library workflow

- The first database initialization seeds 50 editable starter catalogue titles, each with one copy. These are starter inventory records, not a claim about CFRSI's confirmed physical collection.
- Students see title, category, total and available quantities, and only their own request history.
- A request is initially `Pending` and does not reduce availability.
- Admin can approve/reject; when the book is physically handed over, admin sets `Issued`. This reduces available copies by one.
- When the student returns the book, admin sets `Returned`, restoring availability.
- The admin library page shows student identity and request details; those details are never shown to other students.
- Admin can add books, edit titles/authors/categories/copy counts, search/filter requests, and export the request register to CSV.

### Important production setup

Set a long random `SECRET_KEY`, change the default admin password, use HTTPS, restrict server access, and configure persistent backups. Example:
```bash
export SECRET_KEY='replace-with-a-long-random-secret'
export CFRSI_ADMIN_USER='admin'
export CFRSI_ADMIN_PASSWORD='set-a-strong-unique-password'
```
