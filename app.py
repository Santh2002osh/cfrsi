import csv
import io
import os
import re
import secrets
import smtplib
import sqlite3
import uuid
from datetime import date, datetime
from email.message import EmailMessage
from functools import wraps
from pathlib import Path

from flask import (Flask, abort, flash, make_response, redirect, render_template,
                   request, send_from_directory, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

BASE_DIR = Path(__file__).resolve().parent
INSTANCE_DIR = BASE_DIR / "instance"
UPLOAD_DIR = BASE_DIR / "uploads"
DB_PATH = Path(os.environ.get("CFRSI_DB_PATH", INSTANCE_DIR / "cfrsi.sqlite3"))
UPLOAD_DIR.mkdir(exist_ok=True)
INSTANCE_DIR.mkdir(exist_ok=True)

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ.get("SECRET_KEY", "change-this-development-secret-before-deployment"),
    MAX_CONTENT_LENGTH=5 * 1024 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "0") == "1",
)

BATCHES = [
    ("AI", "Artificial Intelligence (AI)", "Explore AI concepts and practical generative AI tools."),
    ("ML", "Machine Learning (ML)", "Build foundations in the machine learning pathway."),
]
ELIGIBILITY = "B.Tech or B.Sc qualification; no prior coding experience required."
STATUSES = ["New", "Shortlisted", "Rejected", "Contacted"]

def db():
    # One authoritative database file on the persistent disk of the central CFRSI server.
    # Clients use the Flask application over HTTP; SQLite is never opened directly by student PCs.
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn

def init_db():
    with db() as con:
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript("""
        CREATE TABLE IF NOT EXISTS students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            email TEXT NOT NULL COLLATE NOCASE UNIQUE,
            mobile TEXT NOT NULL UNIQUE,
            date_of_birth TEXT NOT NULL,
            gender TEXT NOT NULL,
            address TEXT NOT NULL,
            city TEXT NOT NULL,
            state TEXT NOT NULL,
            qualification TEXT NOT NULL,
            college_name TEXT NOT NULL,
            graduation_year INTEGER NOT NULL,
            coding_experience TEXT NOT NULL,
            motivation TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS admins (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS course_batches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            description TEXT NOT NULL,
            duration_months INTEGER NOT NULL DEFAULT 3,
            learning_hours INTEGER NOT NULL DEFAULT 540,
            fee TEXT NOT NULL DEFAULT 'Zero-fee classroom training',
            eligibility TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS registrations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            registration_id TEXT NOT NULL UNIQUE,
            student_id INTEGER NOT NULL UNIQUE REFERENCES students(id) ON DELETE CASCADE,
            batch_id INTEGER NOT NULL REFERENCES course_batches(id),
            resume_filename TEXT,
            status TEXT NOT NULL DEFAULT 'New',
            registered_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS application_status (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            registration_id INTEGER NOT NULL REFERENCES registrations(id) ON DELETE CASCADE,
            status TEXT NOT NULL,
            changed_by TEXT NOT NULL,
            note TEXT,
            changed_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS announcements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            audience TEXT NOT NULL DEFAULT 'all',
            created_at TEXT NOT NULL,
            created_by TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS books (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            book_code TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            author TEXT NOT NULL DEFAULT '',
            category TEXT NOT NULL DEFAULT 'General',
            total_copies INTEGER NOT NULL DEFAULT 1 CHECK(total_copies >= 0),
            description TEXT NOT NULL DEFAULT '',
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS book_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
            book_id INTEGER NOT NULL REFERENCES books(id),
            request_note TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'Pending'
                CHECK(status IN ('Pending','Approved','Rejected','Issued','Returned')),
            requested_at TEXT NOT NULL,
            reviewed_at TEXT,
            reviewed_by INTEGER REFERENCES admins(id),
            admin_note TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_book_requests_student ON book_requests(student_id, id);
        CREATE INDEX IF NOT EXISTS idx_book_requests_book_status ON book_requests(book_id, status);
        """)
        for code, name, description in BATCHES:
            con.execute("""INSERT OR IGNORE INTO course_batches
                (code,name,description,eligibility) VALUES (?,?,?,?)""",
                (code, name, description, ELIGIBILITY))
        starter_books = [('Python Programming', 'Programming'), ('Introduction to Artificial Intelligence', 'AI'), ('Machine Learning with Python', 'Machine Learning'), ('Deep Learning Fundamentals', 'AI'), ('Data Science Handbook', 'Data Science'), ('Practical Statistics for Data Scientists', 'Data Science'), ('Hands-On Machine Learning', 'Machine Learning'), ('Natural Language Processing', 'AI'), ('Computer Vision Basics', 'AI'), ('Generative AI Fundamentals', 'AI'), ('Prompt Engineering Guide', 'Generative AI'), ('Large Language Models', 'Generative AI'), ('Python Crash Course', 'Programming'), ('Automate the Boring Stuff with Python', 'Programming'), ('Learning SQL', 'Database'), ('Database System Concepts', 'Database'), ('Flask Web Development', 'Web Development'), ('HTML and CSS: Design and Build Websites', 'Web Development'), ('JavaScript: The Definitive Guide', 'Web Development'), ('Bootstrap Web Design', 'Web Development'), ('Git and GitHub Essentials', 'Software Development'), ('Clean Code', 'Software Development'), ('The Pragmatic Programmer', 'Software Development'), ('Computer Networking: A Top-Down Approach', 'Networking'), ('Operating System Concepts', 'Computer Science'), ('Computer Organization and Design', 'Computer Science'), ('Algorithms Unlocked', 'Computer Science'), ('Introduction to Algorithms', 'Computer Science'), ('Data Structures and Algorithms in Python', 'Computer Science'), ('Cloud Computing Basics', 'Cloud'), ('AWS Cloud Practitioner Essentials', 'Cloud'), ('DevOps Handbook', 'DevOps'), ('Cybersecurity Essentials', 'Cybersecurity'), ('Web Application Security', 'Cybersecurity'), ('Internet of Things Fundamentals', 'Technology'), ('Robotics: A Very Short Introduction', 'Technology'), ('Mathematics for Machine Learning', 'Mathematics'), ('Linear Algebra and Learning from Data', 'Mathematics'), ('Calculus for Beginners', 'Mathematics'), ('Business Analytics', 'Business'), ('Design Thinking', 'Professional Skills'), ('Communication Skills for Engineers', 'Professional Skills'), ('Project Management Fundamentals', 'Professional Skills'), ('Agile Practice Guide', 'Professional Skills'), ('Critical Thinking', 'Professional Skills'), ('Entrepreneurship Essentials', 'Business'), ('Digital Marketing Fundamentals', 'Business'), ('Excel for Data Analysis', 'Data Science'), ('Power BI for Beginners', 'Data Science'), ('Ethics of Artificial Intelligence', 'AI Ethics')]
        if con.execute("SELECT COUNT(*) FROM books").fetchone()[0] == 0:
            now = datetime.now().isoformat(timespec="seconds")
            for index, (title, category) in enumerate(starter_books, 1):
                con.execute("""INSERT INTO books(book_code,title,category,total_copies,description,created_at)
                    VALUES(?,?,?,?,?,?)""",
                    (f"LIB-{index:03d}", title, category, 1,
                     "Starter catalogue entry. Administrators can edit title, author and copy count.", now))

        admin_user = os.environ.get("CFRSI_ADMIN_USER", "admin")
        admin_pass = os.environ.get("CFRSI_ADMIN_PASSWORD", "ChangeMe!2026")
        if not con.execute("SELECT 1 FROM admins WHERE username=?", (admin_user,)).fetchone():
            con.execute("INSERT INTO admins(username,password_hash,created_at) VALUES(?,?,?)",
                        (admin_user, generate_password_hash(admin_pass), datetime.now().isoformat(timespec="seconds")))

def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_urlsafe(32)
    return session["_csrf"]

@app.context_processor
def inject_globals():
    return {"csrf_token": csrf_token, "current_year": datetime.now().year}

@app.before_request
def protect_posts():
    if request.method == "POST":
        token = request.form.get("_csrf", "")
        if not token or not secrets.compare_digest(token, session.get("_csrf", "")):
            abort(400, "Security token missing or invalid. Please refresh and try again.")

def admin_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not session.get("admin_id"):
            flash("Please sign in as an administrator.", "warning")
            return redirect(url_for("admin_login"))
        return fn(*args, **kwargs)
    return wrapped

def student_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not session.get("student_id"):
            flash("Please sign in to view your student dashboard.", "warning")
            return redirect(url_for("student_login"))
        return fn(*args, **kwargs)
    return wrapped

def send_confirmation(email, name, reg_id, batch):
    host = os.environ.get("SMTP_HOST")
    if not host:
        return False
    msg = EmailMessage()
    msg["Subject"] = f"CFRSI registration confirmation – {reg_id}"
    msg["From"] = os.environ.get("SMTP_FROM", "noreply@localhost")
    msg["To"] = email
    msg.set_content(
        f"Hello {name},\n\nYour CFRSI {batch} registration has been received.\n"
        f"Registration ID: {reg_id}\nApplication status: New\n\n"
        "This is an automated confirmation. CFRSI – Centre for Future Ready Skilling and Innovation."
    )
    with smtplib.SMTP(host, int(os.environ.get("SMTP_PORT", "587")), timeout=15) as server:
        server.starttls()
        user = os.environ.get("SMTP_USER")
        password = os.environ.get("SMTP_PASSWORD")
        if user:
            server.login(user, password or "")
        server.send_message(msg)
    return True

@app.route("/")
def home():
    return render_template("home.html", batches=BATCHES)

@app.route("/programs")
def programs():
    return render_template("programs.html", batches=BATCHES)

@app.route("/program/<code>")
def program_detail(code):
    batch = next((b for b in BATCHES if b[0] == code.upper()), None)
    if not batch:
        abort(404)
    return render_template("program_detail.html", batch=batch)

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "GET":
        return render_template("register.html", batches=BATCHES, today=date.today().isoformat())
    required = ["full_name","email","mobile","date_of_birth","gender","address","city","state",
                "qualification","college_name","graduation_year","batch","coding_experience","motivation","password"]
    data = {k: request.form.get(k, "").strip() for k in required}
    missing = [k for k in required if not data[k]]
    if missing:
        flash("Please complete all required fields.", "danger")
        return render_template("register.html", batches=BATCHES, today=date.today().isoformat(), form=request.form), 400
    if request.form.get("consent") != "on":
        flash("Please confirm the consent statement before submitting.", "danger")
        return render_template("register.html", batches=BATCHES, today=date.today().isoformat(), form=request.form), 400
    email = data["email"].lower()
    mobile = re.sub(r"\s+", "", data["mobile"])
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        flash("Enter a valid email address.", "danger")
        return render_template("register.html", batches=BATCHES, today=date.today().isoformat(), form=request.form), 400
    if not re.fullmatch(r"\+?[0-9]{10,15}", mobile):
        flash("Enter a valid mobile number (10–15 digits, optional + prefix).", "danger")
        return render_template("register.html", batches=BATCHES, today=date.today().isoformat(), form=request.form), 400
    if len(data["password"]) < 8:
        flash("Dashboard password must be at least 8 characters.", "danger")
        return render_template("register.html", batches=BATCHES, today=date.today().isoformat(), form=request.form), 400
    if data["qualification"] not in ["B.Tech", "B.Sc"]:
        flash("The supplied program eligibility is B.Tech or B.Sc.", "danger")
        return render_template("register.html", batches=BATCHES, today=date.today().isoformat(), form=request.form), 400
    if data["batch"] not in ["AI", "ML"]:
        abort(400)
    try:
        grad_year = int(data["graduation_year"])
        if grad_year < 1950 or grad_year > date.today().year + 8:
            raise ValueError()
    except ValueError:
        flash("Enter a valid graduation year.", "danger")
        return render_template("register.html", batches=BATCHES, today=date.today().isoformat(), form=request.form), 400
    resume = request.files.get("resume")
    resume_name = None
    if resume and resume.filename:
        safe = secure_filename(resume.filename)
        if not safe.lower().endswith(".pdf"):
            flash("Resume must be a PDF file.", "danger")
            return render_template("register.html", batches=BATCHES, today=date.today().isoformat(), form=request.form), 400
        content = resume.read(5 * 1024 * 1024 + 1)
        if len(content) > 5 * 1024 * 1024 or not content.startswith(b"%PDF-"):
            flash("Upload a valid PDF resume up to 5 MB.", "danger")
            return render_template("register.html", batches=BATCHES, today=date.today().isoformat(), form=request.form), 400
        resume_name = f"{uuid.uuid4().hex}.pdf"
        (UPLOAD_DIR / resume_name).write_bytes(content)
    reg_id = "CFRSI-" + datetime.now().strftime("%y%m") + "-" + secrets.token_hex(3).upper()
    try:
        with db() as con:
            batch_id = con.execute("SELECT id FROM course_batches WHERE code=?", (data["batch"],)).fetchone()["id"]
            cur = con.execute("""INSERT INTO students
                (full_name,email,mobile,date_of_birth,gender,address,city,state,qualification,college_name,
                 graduation_year,coding_experience,motivation,password_hash,created_at)
                 VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (data["full_name"],email,mobile,data["date_of_birth"],data["gender"],data["address"],
                 data["city"],data["state"],data["qualification"],data["college_name"],grad_year,
                 data["coding_experience"],data["motivation"],generate_password_hash(data["password"]),
                 datetime.now().isoformat(timespec="seconds")))
            student_id = cur.lastrowid
            cur = con.execute("""INSERT INTO registrations
                (registration_id,student_id,batch_id,resume_filename,status,registered_at)
                VALUES(?,?,?,?,?,?)""",
                (reg_id,student_id,batch_id,resume_name,"New",datetime.now().isoformat(timespec="seconds")))
            con.execute("INSERT INTO application_status(registration_id,status,changed_by,note,changed_at) VALUES(?,?,?,?,?)",
                        (cur.lastrowid,"New","System","Registration submitted",datetime.now().isoformat(timespec="seconds")))
    except sqlite3.IntegrityError:
        if resume_name:
            (UPLOAD_DIR / resume_name).unlink(missing_ok=True)
        flash("An account already exists with this email address or mobile number. Please sign in or contact CFRSI.", "danger")
        return render_template("register.html", batches=BATCHES, today=date.today().isoformat(), form=request.form), 409
    try:
        email_sent = send_confirmation(email, data["full_name"], reg_id, data["batch"])
    except Exception:
        email_sent = False
        app.logger.exception("Registration email could not be sent")
    return render_template("registration_success.html", reg_id=reg_id, email=email, email_sent=email_sent)

@app.route("/student/login", methods=["GET","POST"])
def student_login():
    if request.method == "POST":
        email = request.form.get("email","").strip().lower()
        password = request.form.get("password","")
        with db() as con:
            row = con.execute("SELECT * FROM students WHERE email=?", (email,)).fetchone()
        if row and check_password_hash(row["password_hash"], password):
            session.clear()
            session["student_id"] = row["id"]
            return redirect(url_for("student_dashboard"))
        flash("Email or password is incorrect.", "danger")
    return render_template("student_login.html")

@app.route("/student/logout")
def student_logout():
    session.clear()
    flash("You have been signed out.", "success")
    return redirect(url_for("home"))

@app.route("/student")
@student_required
def student_dashboard():
    with db() as con:
        student = con.execute("""SELECT s.*,r.registration_id,r.status,r.registered_at,r.resume_filename,
            b.code batch_code,b.name batch_name FROM students s JOIN registrations r ON r.student_id=s.id
            JOIN course_batches b ON b.id=r.batch_id WHERE s.id=?""", (session["student_id"],)).fetchone()
        announcements = con.execute("""SELECT * FROM announcements WHERE audience IN ('all',?)
            ORDER BY id DESC LIMIT 10""", (student["batch_code"],)).fetchall()
    return render_template("student_dashboard.html", student=student, announcements=announcements)

@app.route("/student/profile", methods=["POST"])
@student_required
def student_profile():
    city = request.form.get("city","").strip()
    address = request.form.get("address","").strip()
    mobile = re.sub(r"\s+","",request.form.get("mobile","").strip())
    if not city or not address or not re.fullmatch(r"\+?[0-9]{10,15}",mobile):
        flash("Enter a valid mobile number, address and city.", "danger")
        return redirect(url_for("student_dashboard"))
    try:
        with db() as con:
            con.execute("UPDATE students SET city=?,address=?,mobile=? WHERE id=?",
                        (city,address,mobile,session["student_id"]))
        flash("Your permitted profile details were updated.", "success")
    except sqlite3.IntegrityError:
        flash("That mobile number is already registered.", "danger")
    return redirect(url_for("student_dashboard"))

@app.route("/admin/login", methods=["GET","POST"])
def admin_login():
    if request.method == "POST":
        username = request.form.get("username","").strip()
        password = request.form.get("password","")
        with db() as con:
            admin = con.execute("SELECT * FROM admins WHERE username=?", (username,)).fetchone()
        if admin and check_password_hash(admin["password_hash"],password):
            session.clear()
            session["admin_id"] = admin["id"]
            session["admin_username"] = admin["username"]
            return redirect(url_for("admin_dashboard"))
        flash("Invalid administrator credentials.", "danger")
    return render_template("admin_login.html")

@app.route("/admin/logout")
def admin_logout():
    session.clear()
    flash("Administrator signed out.", "success")
    return redirect(url_for("home"))

@app.route("/admin")
@admin_required
def admin_dashboard():
    search = request.args.get("q","").strip()
    batch = request.args.get("batch","")
    status = request.args.get("status","")
    where, params = [], []
    if search:
        where.append("(s.full_name LIKE ? OR s.email LIKE ? OR s.mobile LIKE ? OR r.registration_id LIKE ?)")
        params += [f"%{search}%"]*4
    if batch in ["AI","ML"]:
        where.append("b.code=?"); params.append(batch)
    if status in STATUSES:
        where.append("r.status=?"); params.append(status)
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    with db() as con:
        stats = {
            "total": con.execute("SELECT COUNT(*) FROM registrations").fetchone()[0],
            "AI": con.execute("SELECT COUNT(*) FROM registrations r JOIN course_batches b ON b.id=r.batch_id WHERE b.code='AI'").fetchone()[0],
            "ML": con.execute("SELECT COUNT(*) FROM registrations r JOIN course_batches b ON b.id=r.batch_id WHERE b.code='ML'").fetchone()[0],
            "New": con.execute("SELECT COUNT(*) FROM registrations WHERE status='New'").fetchone()[0],
            "Shortlisted": con.execute("SELECT COUNT(*) FROM registrations WHERE status='Shortlisted'").fetchone()[0],
            "Rejected": con.execute("SELECT COUNT(*) FROM registrations WHERE status='Rejected'").fetchone()[0],
            "Contacted": con.execute("SELECT COUNT(*) FROM registrations WHERE status='Contacted'").fetchone()[0],
        }
        rows = con.execute("""SELECT r.id,r.registration_id,r.status,r.registered_at,s.full_name,s.email,s.mobile,
            s.qualification,s.college_name,b.code batch_code FROM registrations r JOIN students s ON s.id=r.student_id
            JOIN course_batches b ON b.id=r.batch_id""" + clause + " ORDER BY r.id DESC", params).fetchall()
    return render_template("admin_dashboard.html", stats=stats, rows=rows, q=search, selected_batch=batch, selected_status=status, statuses=STATUSES)

@app.route("/admin/student/<int:registration_pk>")
@admin_required
def admin_student_detail(registration_pk):
    with db() as con:
        student = con.execute("""SELECT s.*,r.id registration_pk,r.registration_id,r.status,r.registered_at,
            r.resume_filename,b.code batch_code,b.name batch_name FROM registrations r
            JOIN students s ON s.id=r.student_id JOIN course_batches b ON b.id=r.batch_id WHERE r.id=?""",
            (registration_pk,)).fetchone()
        history = con.execute("SELECT * FROM application_status WHERE registration_id=? ORDER BY id DESC",
                              (registration_pk,)).fetchall()
    if not student: abort(404)
    return render_template("admin_student_detail.html", student=student, history=history, statuses=STATUSES)

@app.route("/admin/student/<int:registration_pk>/update", methods=["POST"])
@admin_required
def admin_student_update(registration_pk):
    status = request.form.get("status","")
    if status not in STATUSES: abort(400)
    fields = [request.form.get(k,"").strip() for k in ("full_name","email","mobile","college_name","city")]
    if not all(fields) or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",fields[1]) or not re.fullmatch(r"\+?[0-9]{10,15}",fields[2]):
        flash("Please provide valid name, email, mobile, college and city.", "danger")
        return redirect(url_for("admin_student_detail", registration_pk=registration_pk))
    try:
        with db() as con:
            row = con.execute("SELECT student_id,status FROM registrations WHERE id=?",(registration_pk,)).fetchone()
            if not row: abort(404)
            con.execute("""UPDATE students SET full_name=?,email=?,mobile=?,college_name=?,city=? WHERE id=?""",
                        (*fields,row["student_id"]))
            con.execute("UPDATE registrations SET status=? WHERE id=?",(status,registration_pk))
            if status != row["status"]:
                con.execute("""INSERT INTO application_status(registration_id,status,changed_by,note,changed_at)
                    VALUES(?,?,?,?,?)""",(registration_pk,status,session["admin_username"],"Updated by administrator",datetime.now().isoformat(timespec="seconds")))
        flash("Student record updated.", "success")
    except sqlite3.IntegrityError:
        flash("Email or mobile number is already used by another student.", "danger")
    return redirect(url_for("admin_student_detail", registration_pk=registration_pk))

@app.route("/admin/student/<int:registration_pk>/delete", methods=["POST"])
@admin_required
def admin_student_delete(registration_pk):
    with db() as con:
        row = con.execute("SELECT resume_filename FROM registrations WHERE id=?",(registration_pk,)).fetchone()
        if not row: abort(404)
        con.execute("DELETE FROM registrations WHERE id=?",(registration_pk,))
    if row["resume_filename"]:
        (UPLOAD_DIR / row["resume_filename"]).unlink(missing_ok=True)
    flash("Registration deleted.", "success")
    return redirect(url_for("admin_dashboard"))

@app.route("/admin/resume/<int:registration_pk>")
@admin_required
def admin_resume(registration_pk):
    with db() as con:
        row = con.execute("SELECT resume_filename FROM registrations WHERE id=?",(registration_pk,)).fetchone()
    if not row or not row["resume_filename"]: abort(404)
    return send_from_directory(UPLOAD_DIR, row["resume_filename"], as_attachment=True, download_name=f"{registration_pk}-resume.pdf")

@app.route("/admin/export.csv")
@admin_required
def admin_export():
    with db() as con:
        rows = con.execute("""SELECT r.registration_id,s.full_name,s.email,s.mobile,s.qualification,s.college_name,
            b.code,r.registered_at,r.status FROM registrations r JOIN students s ON s.id=r.student_id
            JOIN course_batches b ON b.id=r.batch_id ORDER BY r.id DESC""").fetchall()
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Registration ID","Student name","Email","Phone","Qualification","College","Batch","Registration date","Status"])
    for row in rows: writer.writerow(list(row))
    response = make_response("\\ufeff" + out.getvalue())
    response.headers["Content-Type"] = "text/csv; charset=utf-8"
    response.headers["Content-Disposition"] = "attachment; filename=cfrsi-registrations.csv"
    return response

@app.route("/admin/announcements", methods=["GET","POST"])
@admin_required
def admin_announcements():
    if request.method == "POST":
        title = request.form.get("title","").strip()
        body = request.form.get("body","").strip()
        audience = request.form.get("audience","all")
        if title and body and audience in ["all","AI","ML"]:
            with db() as con:
                con.execute("INSERT INTO announcements(title,body,audience,created_at,created_by) VALUES(?,?,?,?,?)",
                            (title,body,audience,datetime.now().isoformat(timespec="seconds"),session["admin_username"]))
            flash("Announcement published.", "success")
        else:
            flash("Enter a title, message and valid audience.", "danger")
        return redirect(url_for("admin_announcements"))
    with db() as con:
        items = con.execute("SELECT * FROM announcements ORDER BY id DESC").fetchall()
    return render_template("admin_announcements.html", announcements=items)

@app.route("/admin/announcements/<int:item_id>/delete", methods=["POST"])
@admin_required
def delete_announcement(item_id):
    with db() as con: con.execute("DELETE FROM announcements WHERE id=?",(item_id,))
    flash("Announcement deleted.", "success")
    return redirect(url_for("admin_announcements"))


@app.route("/student/library")
@student_required
def student_library():
    query = request.args.get("q", "").strip()
    category = request.args.get("category", "").strip()
    where = ["b.active=1"]
    params = []
    if query:
        where.append("(b.title LIKE ? OR b.author LIKE ? OR b.book_code LIKE ? OR b.category LIKE ?)")
        params.extend([f"%{query}%"] * 4)
    if category:
        where.append("b.category=?")
        params.append(category)
    with db() as con:
        books = con.execute("""SELECT b.*,
            (b.total_copies - COALESCE((SELECT COUNT(*) FROM book_requests br
                WHERE br.book_id=b.id AND br.status='Issued'),0)) AS available_copies,
            EXISTS(SELECT 1 FROM book_requests mine WHERE mine.book_id=b.id
                AND mine.student_id=? AND mine.status IN ('Pending','Approved','Issued')) AS my_active_request
            FROM books b WHERE """ + " AND ".join(where) + " ORDER BY b.title", [session["student_id"], *params]).fetchall()
        categories = con.execute("SELECT DISTINCT category FROM books WHERE active=1 ORDER BY category").fetchall()
        mine = con.execute("""SELECT br.id,br.status,br.requested_at,br.reviewed_at,br.admin_note,
            b.book_code,b.title FROM book_requests br JOIN books b ON b.id=br.book_id
            WHERE br.student_id=? ORDER BY br.id DESC LIMIT 30""", (session["student_id"],)).fetchall()
    return render_template("student_library.html", books=books, requests=mine,
                           categories=categories, q=query, selected_category=category)

@app.route("/student/library/request/<int:book_id>", methods=["POST"])
@student_required
def student_book_request(book_id):
    note = request.form.get("request_note", "").strip()[:500]
    with db() as con:
        book = con.execute("SELECT id,title,active FROM books WHERE id=?", (book_id,)).fetchone()
        if not book or not book["active"]:
            abort(404)
        issued = con.execute("SELECT COUNT(*) FROM book_requests WHERE book_id=? AND status='Issued'",
                             (book_id,)).fetchone()[0]
        total = con.execute("SELECT total_copies FROM books WHERE id=?", (book_id,)).fetchone()[0]
        if issued >= total:
            flash("This book is currently unavailable. Please check the catalogue again later.", "warning")
            return redirect(url_for("student_library"))
        existing = con.execute("""SELECT id FROM book_requests WHERE student_id=? AND book_id=?
            AND status IN ('Pending','Approved','Issued')""", (session["student_id"], book_id)).fetchone()
        if existing:
            flash("You already have an active request for this book.", "info")
        else:
            con.execute("""INSERT INTO book_requests(student_id,book_id,request_note,status,requested_at)
                VALUES(?,?,?,'Pending',?)""",
                (session["student_id"], book_id, note, datetime.now().isoformat(timespec="seconds")))
            flash("Your request has been recorded. CFRSI staff will review it.", "success")
    return redirect(url_for("student_library"))

@app.route("/admin/library")
@admin_required
def admin_library():
    query = request.args.get("q", "").strip()
    status = request.args.get("status", "").strip()
    where, params = [], []
    if query:
        where.append("(b.title LIKE ? OR b.book_code LIKE ? OR s.full_name LIKE ? OR s.email LIKE ?)")
        params.extend([f"%{query}%"] * 4)
    if status in ["Pending","Approved","Rejected","Issued","Returned"]:
        where.append("br.status=?"); params.append(status)
    with db() as con:
        stats = {
            "titles": con.execute("SELECT COUNT(*) FROM books WHERE active=1").fetchone()[0],
            "copies": con.execute("SELECT COALESCE(SUM(total_copies),0) FROM books WHERE active=1").fetchone()[0],
            "issued": con.execute("SELECT COUNT(*) FROM book_requests WHERE status='Issued'").fetchone()[0],
            "pending": con.execute("SELECT COUNT(*) FROM book_requests WHERE status='Pending'").fetchone()[0],
        }
        books = con.execute("""SELECT b.*,
            (b.total_copies-COALESCE((SELECT COUNT(*) FROM book_requests x
                WHERE x.book_id=b.id AND x.status='Issued'),0)) available_copies
            FROM books b WHERE b.active=1 ORDER BY b.book_code""").fetchall()
        requests = con.execute("""SELECT br.*,b.book_code,b.title,s.full_name,s.email,s.mobile,
            r.registration_id FROM book_requests br JOIN books b ON b.id=br.book_id
            JOIN students s ON s.id=br.student_id LEFT JOIN registrations r ON r.student_id=s.id
            """ + ((" WHERE " + " AND ".join(where)) if where else "") + " ORDER BY br.id DESC", params).fetchall()
    return render_template("admin_library.html", stats=stats, books=books, requests=requests,
                           q=query, selected_status=status)

@app.route("/admin/library/book", methods=["POST"])
@admin_required
def admin_library_add_book():
    title = request.form.get("title", "").strip()
    author = request.form.get("author", "").strip()
    category = request.form.get("category", "General").strip() or "General"
    try:
        copies = int(request.form.get("total_copies", "1"))
        if not title or copies < 0 or copies > 10000:
            raise ValueError()
    except ValueError:
        flash("Enter a book title and a valid non-negative copy count.", "danger")
        return redirect(url_for("admin_library"))
    with db() as con:
        next_id = con.execute("SELECT COALESCE(MAX(id),0)+1 FROM books").fetchone()[0]
        code = f"LIB-{next_id:03d}"
        con.execute("""INSERT INTO books(book_code,title,author,category,total_copies,description,created_at)
            VALUES(?,?,?,?,?,?,?)""", (code,title,author,category,copies,
            request.form.get("description","").strip()[:1000],datetime.now().isoformat(timespec="seconds")))
    flash(f"Book added with catalogue code {code}.", "success")
    return redirect(url_for("admin_library"))

@app.route("/admin/library/book/<int:book_id>/update", methods=["POST"])
@admin_required
def admin_library_update_book(book_id):
    title = request.form.get("title","").strip()
    author = request.form.get("author","").strip()
    category = request.form.get("category","General").strip() or "General"
    try:
        copies = int(request.form.get("total_copies",""))
        if not title or copies < 0 or copies > 10000:
            raise ValueError()
    except ValueError:
        flash("Enter a valid title and non-negative copy count.", "danger")
        return redirect(url_for("admin_library"))
    with db() as con:
        issued = con.execute("SELECT COUNT(*) FROM book_requests WHERE book_id=? AND status='Issued'",(book_id,)).fetchone()[0]
        if copies < issued:
            flash(f"Cannot set total copies below the {issued} currently issued copies.", "danger")
            return redirect(url_for("admin_library"))
        con.execute("UPDATE books SET title=?,author=?,category=?,total_copies=?,description=? WHERE id=?",
                    (title,author,category,copies,request.form.get("description","").strip()[:1000],book_id))
    flash("Book details updated.", "success")
    return redirect(url_for("admin_library"))

@app.route("/admin/library/request/<int:request_id>/status", methods=["POST"])
@admin_required
def admin_library_request_status(request_id):
    new_status = request.form.get("status","")
    if new_status not in ["Approved","Rejected","Issued","Returned"]:
        abort(400)
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        req = con.execute("""SELECT br.*,b.title,b.total_copies FROM book_requests br
            JOIN books b ON b.id=br.book_id WHERE br.id=?""", (request_id,)).fetchone()
        if not req: abort(404)
        if new_status == "Issued":
            if req["status"] not in ["Pending","Approved"]:
                flash("Only pending or approved requests can be issued.", "warning")
                return redirect(url_for("admin_library"))
            issued = con.execute("SELECT COUNT(*) FROM book_requests WHERE book_id=? AND status='Issued'",
                                 (req["book_id"],)).fetchone()[0]
            if issued >= req["total_copies"]:
                flash("No copies are currently available. The request was not issued.", "danger")
                return redirect(url_for("admin_library"))
        elif new_status == "Returned" and req["status"] != "Issued":
            flash("Only an issued book can be marked as returned.", "danger")
            return redirect(url_for("admin_library"))
        elif new_status in ["Approved","Rejected"] and req["status"] != "Pending":
            flash("Only pending requests can be approved or rejected.", "warning")
            return redirect(url_for("admin_library"))
        con.execute("""UPDATE book_requests SET status=?,reviewed_at=?,reviewed_by=?,admin_note=?
            WHERE id=?""", (new_status,datetime.now().isoformat(timespec="seconds"),session["admin_id"],
            request.form.get("admin_note","").strip()[:500],request_id))
    flash(f"Book request marked {new_status.lower()}.", "success")
    return redirect(url_for("admin_library"))

@app.route("/admin/library/export.csv")
@admin_required
def admin_library_export():
    with db() as con:
        rows = con.execute("""SELECT br.id,b.book_code,b.title,s.full_name,s.email,s.mobile,
            r.registration_id,br.status,br.requested_at,br.reviewed_at,br.admin_note
            FROM book_requests br JOIN books b ON b.id=br.book_id JOIN students s ON s.id=br.student_id
            LEFT JOIN registrations r ON r.student_id=s.id ORDER BY br.id DESC""").fetchall()
    out = io.StringIO(); writer = csv.writer(out)
    writer.writerow(["Request ID","Book code","Book title","Student","Email","Mobile","Registration ID","Status","Requested at","Reviewed at","Admin note"])
    for row in rows: writer.writerow(list(row))
    response = make_response("\\ufeff" + out.getvalue())
    response.headers["Content-Type"] = "text/csv; charset=utf-8"
    response.headers["Content-Disposition"] = "attachment; filename=cfrsi-library-requests.csv"
    return response


@app.errorhandler(413)
def too_large(_):
    return render_template("error.html", code=413, message="The uploaded file is larger than the 5 MB limit."), 413

@app.errorhandler(400)
def bad_request(error):
    return render_template("error.html", code=400, message=getattr(error,"description","The request could not be processed.")), 400

@app.errorhandler(404)
def not_found(_):
    return render_template("error.html", code=404, message="The page or record you requested could not be found."), 404

init_db()

if __name__ == "__main__":
    app.run(host=os.environ.get("HOST","127.0.0.1"), port=int(os.environ.get("PORT","5000")),
            debug=os.environ.get("FLASK_DEBUG","0") == "1")
