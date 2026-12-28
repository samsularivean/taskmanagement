from fastapi import FastAPI, Request, Depends, Form, File, UploadFile, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session, joinedload
from itsdangerous import URLSafeSerializer
from passlib.context import CryptContext
from .config import settings
from .database import get_db, engine, Base, SessionLocal
from .models import User, DailyTask, TaskWorkflow, AuditLog, Category, TaskStatus
import os
import re
from datetime import date, datetime
from io import BytesIO
from pathlib import Path
from urllib.parse import urlencode

Base.metadata.create_all(bind=engine)
def ensure_settings_defaults():
    db = SessionLocal()
    try:
        if db.query(Category).count() == 0:
            db.add_all([
                Category(name=name, slug=name.lower().replace(" ", "-"), color=color)
                for name, color in [
                    ("Operasional", "#0ea5e9"),
                    ("Development", "#7c3aed"),
                    ("Meeting", "#f59e0b"),
                    ("Maintenance", "#10b981"),
                ]
            ])
        if db.query(TaskStatus).count() == 0:
            db.add_all([
                TaskStatus(name=name, slug=name.lower().replace(" ", "-"), color=color)
                for name, color in [
                    ("Backlog", "#94a3b8"),
                    ("To Do", "#818cf8"),
                    ("In Progress", "#38bdf8"),
                    ("Review", "#fbbf24"),
                    ("Done", "#34d399"),
                    ("Blocked", "#fb7185"),
                ]
            ])
        db.commit()
    finally:
        db.close()

ensure_settings_defaults()
app = FastAPI(title="Task Management")
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")

LOGO_PATH = Path(__file__).resolve().parent / "static" / "uploads" / "logo.png"

def current_logo_path():
    return LOGO_PATH if LOGO_PATH.is_file() else None

def current_logo_url():
    logo_path = current_logo_path()
    if not logo_path:
        return None
    return f"/static/uploads/logo.png?v={logo_path.stat().st_mtime_ns}"

templates.env.globals["brand_logo_url"] = current_logo_url

pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")
serializer = URLSafeSerializer(settings.SECRET_KEY)

def current_user(request: Request, db: Session = Depends(get_db)):
    cookie = request.cookies.get(settings.SESSION_COOKIE_NAME)
    if not cookie:
        return None
    try:
        uid = serializer.loads(cookie)
    except Exception:
        return None
    return db.get(User, uid)

def require_admin(user=Depends(current_user)):
    if not user:
        raise HTTPException(status_code=307, headers={"location": "/login"})
    if user.role != "admin":
        raise HTTPException(status_code=403)
    return user

@app.get("/", response_class=HTMLResponse)
def root(request: Request, user=Depends(current_user)):
    if user: return RedirectResponse("/dashboard", status_code=302)
    return RedirectResponse("/login", status_code=302)

@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse(request, "login.html")

@app.post("/login")
def login(request: Request, username: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    user = db.query(User).filter((User.username==username)|(User.email==username)).first()
    if not user or not pwd.verify(password, user.password_hash):
        return templates.TemplateResponse(request, "login.html", {"error": "Username atau password salah"}, status_code=401)
    resp = RedirectResponse("/dashboard", status_code=302)
    resp.set_cookie(settings.SESSION_COOKIE_NAME, serializer.dumps(user.id), httponly=True, samesite="lax")
    return resp

@app.get("/logout")
def logout():
    resp = RedirectResponse("/login", status_code=302)
    resp.delete_cookie(settings.SESSION_COOKIE_NAME)
    return resp

@app.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request, user=Depends(current_user), db: Session = Depends(get_db)):
    if not user: return RedirectResponse("/login", status_code=302)
    total_users = db.query(User).count()
    total_tasks = db.query(DailyTask).count()
    db_ok = True
    try:
        db.execute(__import__("sqlalchemy").text("SELECT 1"))
    except Exception:
        db_ok = False
    recent = db.query(DailyTask).order_by(DailyTask.created_at.desc()).limit(5).all()
    configured_statuses = db.query(TaskStatus).order_by(TaskStatus.name).all()
    status_counts = {
        status.name: db.query(DailyTask).filter(DailyTask.status == status.name).count()
        for status in configured_statuses
    }
    my_tasks = db.query(DailyTask).filter(DailyTask.user_id==user.id).count()
    return templates.TemplateResponse(request, "dashboard.html", {
        "user": user,
        "total_users": total_users,
        "total_tasks": total_tasks,
        "my_tasks": my_tasks,
        "db_ok": db_ok,
        "recent": recent,
        "status_counts": status_counts,
        "status_chart": [
            {"name": status.name, "count": status_counts[status.name], "color": status.color}
            for status in configured_statuses
        ],
    })

# Tasks CRUD
def build_task_query(db: Session, q: str="", status: str="", priority: str="", category: str="", date_from: str="", date_to: str=""):
    query = db.query(DailyTask).options(joinedload(DailyTask.owner))
    if q:
        query = query.filter(DailyTask.title.ilike(f"%{q}%"))
    if status:
        query = query.filter(DailyTask.status == status)
    if priority:
        query = query.filter(DailyTask.priority == priority)
    if category:
        query = query.filter(DailyTask.category == category)
    try:
        from_date = date.fromisoformat(date_from) if date_from else None
        to_date = date.fromisoformat(date_to) if date_to else None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Format tanggal filter tidak valid") from exc
    if from_date and to_date and from_date > to_date:
        raise HTTPException(status_code=422, detail="Tanggal awal tidak boleh melewati tanggal akhir")
    if from_date:
        query = query.filter(DailyTask.due_date >= from_date)
    if to_date:
        query = query.filter(DailyTask.due_date <= to_date)
    return query


def task_export_query(q: str, status: str, priority: str, category: str, date_from: str, date_to: str):
    return urlencode({
        key: value for key, value in {
            "q": q,
            "status": status,
            "priority": priority,
            "category": category,
            "date_from": date_from,
            "date_to": date_to,
        }.items() if value
    })


@app.get("/tasks", response_class=HTMLResponse)
def tasks_list(request: Request, user=Depends(current_user), db: Session = Depends(get_db), q: str="", status: str="", priority: str="", category: str="", date_from: str="", date_to: str="", page: int=1):
    if not user: return RedirectResponse("/login", status_code=302)
    query = build_task_query(db, q, status, priority, category, date_from, date_to)
    page = max(page, 1)
    per_page=10
    total=query.count()
    tasks = query.order_by(DailyTask.created_at.desc()).offset((page-1)*per_page).limit(per_page).all()
    pages=(total+per_page-1)//per_page
    if pages and page > pages:
        page = pages
        tasks = query.order_by(DailyTask.created_at.desc()).offset((page-1)*per_page).limit(per_page).all()
    categories = db.query(Category).order_by(Category.name).all()
    statuses = db.query(TaskStatus).order_by(TaskStatus.name).all()
    today = date.today().isoformat()
    return templates.TemplateResponse(request, "tasks_list.html", {
        "user": user, "tasks": tasks, "q": q, "status": status,
        "priority": priority, "category": category, "date_from": date_from,
        "date_to": date_to, "page": page, "pages": pages, "total": total,
        "categories": categories, "statuses": statuses,
        "date_from_value": date_from or today,
        "date_to_value": date_to or today,
        "export_query": task_export_query(q, status, priority, category, date_from, date_to),
    })

@app.get("/tasks/print", response_class=HTMLResponse)
def tasks_print(request: Request, user=Depends(current_user), db: Session=Depends(get_db),
    q: str="", status: str="", priority: str="", category: str="", date_from: str="", date_to: str=""):
    if not user: return RedirectResponse("/login", status_code=302)
    tasks = build_task_query(db, q, status, priority, category, date_from, date_to).order_by(DailyTask.created_at.desc()).all()
    return templates.TemplateResponse(request, "tasks_print.html", {
        "user": user, "tasks": tasks, "total": len(tasks),
        "generated_at": datetime.now().strftime("%d %b %Y %H:%M"),
    })

@app.get("/tasks/export/excel")
def tasks_export_excel(request: Request, user=Depends(current_user), db: Session=Depends(get_db),
    q: str="", status: str="", priority: str="", category: str="", date_from: str="", date_to: str=""):
    if not user: return RedirectResponse("/login", status_code=302)
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    tasks = build_task_query(db, q, status, priority, category, date_from, date_to).order_by(DailyTask.created_at.desc()).all()
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Daftar Tugas"
    sheet.sheet_view.showGridLines = False
    headers = ["Kode", "Judul", "User", "Deskripsi", "Kategori", "Prioritas", "Status", "Progres (%)", "Tanggal Mulai", "Tenggat"]
    sheet.merge_cells(start_row=1, start_column=2, end_row=1, end_column=len(headers))
    sheet.cell(row=1, column=2, value="Task Management · Daftar Tugas").font = Font(bold=True, size=16, color="312E81")
    sheet.merge_cells(start_row=2, start_column=2, end_row=2, end_column=len(headers))
    sheet.cell(row=2, column=2, value=f"Diekspor {datetime.now().strftime('%d %b %Y %H:%M')}").font = Font(size=10, color="667085")
    logo_path = current_logo_path()
    if logo_path:
        from openpyxl.drawing.image import Image as SpreadsheetImage
        image = SpreadsheetImage(str(logo_path))
        image.width = 88
        image.height = 48
        image.anchor = "A1"
        sheet.add_image(image)
    sheet.row_dimensions[1].height = 30
    sheet.row_dimensions[2].height = 20
    header_row = 4
    for column, header in enumerate(headers, start=1):
        cell = sheet.cell(row=header_row, column=column, value=header)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill(fill_type="solid", fgColor="312E81")
        cell.alignment = Alignment(vertical="center")
    for task in tasks:
        values = [
            task.task_code, task.title, task.owner.username, task.description or "", task.category,
            task.priority, task.status, task.progress or 0, task.start_date, task.due_date,
        ]
        row = sheet.max_row + 1
        for column, value in enumerate(values, start=1):
            cell = sheet.cell(row=row, column=column, value=value)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            if column <= 7 and isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
                cell.value = "'" + value
    sheet.freeze_panes = "A5"
    sheet.auto_filter.ref = f"A{header_row}:J{sheet.max_row}"
    sheet.row_dimensions[header_row].height = 24
    for column, width in {"A": 18, "B": 36, "C": 22, "D": 50, "E": 20, "F": 14, "G": 18, "H": 14, "I": 18, "J": 18}.items():
        sheet.column_dimensions[column].width = width
    for row in sheet.iter_rows(min_row=header_row+1, min_col=9, max_col=10):
        for cell in row:
            cell.number_format = "yyyy-mm-dd"
    sheet.print_area = f"A1:J{sheet.max_row}"
    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="task-list.xlsx"'},
    )

@app.get("/tasks/export/pdf")
def tasks_export_pdf(request: Request, user=Depends(current_user), db: Session=Depends(get_db),
    q: str="", status: str="", priority: str="", category: str="", date_from: str="", date_to: str=""):
    if not user: return RedirectResponse("/login", status_code=302)
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Image as PDFImage, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape
    tasks = build_task_query(db, q, status, priority, category, date_from, date_to).order_by(DailyTask.created_at.desc()).all()
    output = BytesIO()
    document = SimpleDocTemplate(
        output, pagesize=landscape(A4), rightMargin=12*mm, leftMargin=12*mm,
        topMargin=12*mm, bottomMargin=12*mm, title="Daftar Tugas",
    )
    styles = getSampleStyleSheet()
    title_style = styles["Title"]
    cell_style = ParagraphStyle("TaskCell", parent=styles["BodyText"], fontName="Helvetica", fontSize=7.5, leading=9, alignment=TA_LEFT)
    header_style = ParagraphStyle("TaskHeader", parent=cell_style, fontName="Helvetica-Bold", textColor=colors.white)
    story = []
    logo_path = current_logo_path()
    if logo_path:
        story.extend([PDFImage(str(logo_path), width=32*mm, height=16*mm, kind="proportional"), Spacer(1, 3*mm)])
    story.extend([
        Paragraph("Daftar Tugas", title_style),
        Paragraph(f"{len(tasks)} tugas · Dicetak {datetime.now().strftime('%d %b %Y %H:%M')}", styles["Normal"]),
        Spacer(1, 7*mm),
    ])
    headers = ["Kode", "Judul", "User", "Kategori", "Prioritas", "Status", "Progres", "Tenggat"]
    rows = [[Paragraph(escape(header), header_style) for header in headers]]
    for task in tasks:
        values = [
            task.task_code, task.title, task.owner.username, task.category, task.priority,
            task.status, f"{task.progress or 0}%", task.due_date or "-",
        ]
        rows.append([Paragraph(escape(str(value or "-")), cell_style) for value in values])
    table = Table(rows, colWidths=[25*mm, 55*mm, 30*mm, 31*mm, 22*mm, 28*mm, 19*mm, 27*mm], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#312E81")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#D9DEEA")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F5F6FA")]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(table)
    document.build(story)
    output.seek(0)
    return StreamingResponse(
        output,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="task-list.pdf"'},
    )

@app.get("/tasks/new", response_class=HTMLResponse)
def task_new(request: Request, user=Depends(current_user), db: Session = Depends(get_db), saved_id: int | None=None):
    if not user: return RedirectResponse("/login", status_code=302)
    saved_task = db.get(DailyTask, saved_id) if saved_id else None
    if saved_id and (not saved_task or (saved_task.user_id != user.id and user.role != "admin")):
        raise HTTPException(404)
    categories = db.query(Category).order_by(Category.name).all()
    statuses = db.query(TaskStatus).order_by(TaskStatus.name).all()
    return templates.TemplateResponse(request, "task_form.html", {
        "user": user, "task": None, "saved_task": saved_task,
        "categories": categories, "statuses": statuses,
        "today": date.today().isoformat(),
    })

@app.post("/tasks/new")
def task_create(request: Request, user=Depends(current_user), db: Session = Depends(get_db),
    title: str=Form(...), description: str=Form(""), category: str=Form("Operasional"),
    priority: str=Form("Medium"), status: str=Form("Done"), progress: int=Form(100),
    start_date: str=Form(""), due_date: str=Form(""), task_code: str=Form("")):
    if not user: return RedirectResponse("/login", status_code=302)
    category_exists = db.query(Category).filter(Category.name == category).first()
    status_exists = db.query(TaskStatus).filter(TaskStatus.name == status).first()
    if not category_exists or not status_exists:
        raise HTTPException(status_code=400, detail="Pilih kategori dan status yang tersedia")
    year = __import__('datetime').datetime.now().year
    code = task_code.strip() if task_code else f"TSK-{year}-{db.query(DailyTask).count()+1:03d}"
    if db.query(DailyTask).filter(DailyTask.task_code == code).first():
        suffix = db.query(DailyTask).count() + 1
        code = f"TSK-{year}-{suffix:03d}"
        while db.query(DailyTask).filter(DailyTask.task_code == code).first():
            suffix += 1
            code = f"TSK-{year}-{suffix:03d}"
    today = date.today()
    t = DailyTask(user_id=user.id, task_code=code, title=title, description=description, category=category,
        priority=priority, status=status, progress=(100 if status=="Done" else max(0, min(progress, 100))),
        start_date=date.fromisoformat(start_date) if start_date else today,
        due_date=date.fromisoformat(due_date) if due_date else today,
        completed_at=datetime.utcnow() if status=="Done" else None)
    db.add(t); db.commit(); db.refresh(t)
    db.add(TaskWorkflow(task_id=t.id, step_name="Created", from_status=None, to_status=status, note="Task created", updated_by=user.id))
    db.commit()
    return RedirectResponse(f"/tasks/new?saved_id={t.id}", status_code=303)

@app.get("/tasks/{tid}", response_class=HTMLResponse)
def task_detail(request: Request, tid: int, user=Depends(current_user), db: Session = Depends(get_db)):
    if not user: return RedirectResponse("/login", status_code=302)
    t = db.get(DailyTask, tid)
    if not t or (t.user_id != user.id and user.role != "admin"): raise HTTPException(404)
    statuses = db.query(TaskStatus).order_by(TaskStatus.name).all()
    return templates.TemplateResponse(request, "task_detail.html", {"user": user, "task": t, "statuses": statuses})

@app.get("/tasks/{tid}/edit", response_class=HTMLResponse)
def task_edit_page(request: Request, tid: int, user=Depends(current_user), db: Session = Depends(get_db)):
    if not user: return RedirectResponse("/login", status_code=302)
    t = db.get(DailyTask, tid)
    if not t or (t.user_id != user.id and user.role != "admin"): raise HTTPException(404)
    categories = db.query(Category).order_by(Category.name).all()
    statuses = db.query(TaskStatus).order_by(TaskStatus.name).all()
    return templates.TemplateResponse(request, "task_form.html", {"user": user, "task": t, "categories": categories, "statuses": statuses})

@app.post("/tasks/{tid}/edit")
def task_update(request: Request, tid: int, user=Depends(current_user), db: Session = Depends(get_db),
    title: str=Form(...), description: str=Form(""), category: str=Form("Operasional"),
    priority: str=Form("Medium"), status: str=Form("To Do"), progress: int=Form(0),
    start_date: str=Form(""), due_date: str=Form("")):
    if not user: return RedirectResponse("/login", status_code=302)
    t = db.get(DailyTask, tid)
    if not t or (t.user_id != user.id and user.role != "admin"): raise HTTPException(404)
    if not db.query(Category).filter(Category.name == category).first():
        raise HTTPException(status_code=400, detail="Kategori tidak tersedia")
    if not db.query(TaskStatus).filter(TaskStatus.name == status).first():
        raise HTTPException(status_code=400, detail="Status tidak tersedia")
    from datetime import date, datetime
    old = t.status
    t.title=title; t.description=description; t.category=category; t.priority=priority
    t.status=status; t.progress=max(0, min(progress, 100))
    if status=="Done": t.progress=100
    t.start_date=date.fromisoformat(start_date) if start_date else None
    t.due_date=date.fromisoformat(due_date) if due_date else None
    if status=="Done" and not t.completed_at: t.completed_at=datetime.utcnow()
    if status!="Done": t.completed_at=None
    if old != status:
        db.add(TaskWorkflow(task_id=t.id, step_name="Status changed", from_status=old, to_status=status, note="Quick update", updated_by=user.id))
    db.commit()
    return RedirectResponse(f"/tasks/{tid}", status_code=302)

@app.post("/tasks/{tid}/status")
def task_status(request: Request, tid: int, user=Depends(current_user), db: Session = Depends(get_db), status: str=Form(...)):
    if not user: return RedirectResponse("/login", status_code=302)
    t = db.get(DailyTask, tid)
    if not t or (t.user_id != user.id and user.role != "admin"): raise HTTPException(404)
    if not db.query(TaskStatus).filter(TaskStatus.name == status).first():
        raise HTTPException(status_code=400, detail="Status tidak tersedia")
    from datetime import datetime
    old=t.status; t.status=status
    if status=="Done" and not t.completed_at: t.completed_at=datetime.utcnow()
    if status!="Done": t.completed_at=None
    if status=="Done": t.progress=100
    db.add(TaskWorkflow(task_id=t.id, step_name="Quick status", from_status=old, to_status=status, note="", updated_by=user.id))
    db.commit()
    return RedirectResponse(f"/tasks/{tid}", status_code=302)

@app.post("/tasks/{tid}/delete")
def task_delete(request: Request, tid: int, user=Depends(current_user), db: Session = Depends(get_db)):
    if not user: return RedirectResponse("/login", status_code=302)
    t = db.get(DailyTask, tid)
    if not t or (t.user_id != user.id and user.role != "admin"): raise HTTPException(404)
    db.delete(t); db.commit()
    return RedirectResponse("/tasks", status_code=302)

# User management (admin)
@app.get("/users", response_class=HTMLResponse)
def users_list(request: Request, admin=Depends(require_admin), db: Session = Depends(get_db), q: str="", page: int=1, error: str=""):
    query = db.query(User)
    if q:
        query = query.filter((User.username.ilike(f"%{q}%")) | (User.email.ilike(f"%{q}%")))
    page = max(page, 1)
    per_page = 10
    total = query.count()
    pages = (total + per_page - 1) // per_page
    if pages and page > pages:
        page = pages
    users = query.order_by(User.created_at.desc()).offset((page-1)*per_page).limit(per_page).all()
    return templates.TemplateResponse(request, "users.html", {
        "user": admin, "users": users, "total": total, "q": q,
        "page": page, "pages": pages, "error": error,
    })

@app.post("/users/new")
def user_create(request: Request, admin=Depends(require_admin), db: Session = Depends(get_db), username: str=Form(...), email: str=Form(...), password: str=Form(...), role: str=Form("user")):
    existing = db.query(User).filter((User.username==username) | (User.email==email)).first()
    if existing:
        users = db.query(User).order_by(User.created_at.desc()).all()
        return templates.TemplateResponse(
            request, "users.html",
            {"user": admin, "users": users, "total": len(users), "q": "", "page": 1, "pages": 1,
             "error": "Username atau email sudah digunakan"},
            status_code=400,
        )
    role = role if role in ("admin","user") else "user"
    db.add(User(username=username, email=email, password_hash=pwd.hash(password), role=role))
    db.commit()
    return RedirectResponse("/users", status_code=302)

@app.post("/users/{uid}/role")
def user_update_role(request: Request, uid: int, role: str=Form(...), admin=Depends(require_admin), db: Session=Depends(get_db)):
    if role not in ("admin", "user"):
        raise HTTPException(status_code=422, detail="Role tidak valid")
    target = db.get(User, uid)
    if not target:
        raise HTTPException(404)
    if target.id == admin.id and role != target.role:
        return users_list(request, admin, db, error="Role akun yang sedang digunakan tidak dapat diubah")
    if target.role == "admin" and role != "admin" and db.query(User).filter(User.role == "admin").count() <= 1:
        return users_list(request, admin, db, error="Tidak dapat mengubah role admin terakhir")
    target.role = role
    db.commit()
    return RedirectResponse("/users", status_code=302)

@app.post("/users/{uid}/delete")
def user_delete(request: Request, uid: int, admin=Depends(require_admin), db: Session = Depends(get_db)):
    u = db.get(User, uid)
    if u and u.id != admin.id:
        db.delete(u); db.commit()
    return RedirectResponse("/users", status_code=302)

# Settings (admin)
def require_settings(admin=Depends(require_admin)):
    return admin

@app.get("/settings")
def settings_home(admin=Depends(require_settings)):
    return RedirectResponse("/settings/categories", status_code=302)

@app.get("/settings/categories", response_class=HTMLResponse)
def settings_categories(request: Request, admin=Depends(require_settings), db: Session = Depends(get_db), q: str="", page: int=1, error: str=""):
    query = db.query(Category)
    if q:
        query = query.filter(Category.name.ilike(f"%{q}%"))
    page = max(page, 1)
    per_page = 10
    total = query.count()
    pages = (total + per_page - 1) // per_page
    if pages and page > pages:
        page = pages
    items = query.order_by(Category.created_at.desc()).offset((page-1)*per_page).limit(per_page).all()
    return templates.TemplateResponse(request, "settings/categories.html", {
        "user": admin, "items": items, "total": total, "q": q, "page": page, "pages": pages, "error": error,
    })

@app.post("/settings/categories/new")
def settings_category_create(request: Request, admin=Depends(require_settings), db: Session = Depends(get_db), name: str=Form(...), color: str=Form("#7c3aed")):
    name = name.strip()
    slug = name.lower().replace(" ", "-")
    if not name or db.query(Category).filter((Category.slug==slug) | (Category.name.ilike(name))).first():
        return settings_categories(request, admin, db, error="Nama kategori kosong atau sudah digunakan")
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise HTTPException(status_code=400, detail="Warna kategori tidak valid")
    db.add(Category(name=name, slug=slug, color=color))
    db.commit()
    return RedirectResponse("/settings/categories", status_code=302)

@app.post("/settings/categories/{cid}/delete")
def settings_category_delete(request: Request, cid: int, admin=Depends(require_settings), db: Session = Depends(get_db)):
    c = db.get(Category, cid)
    if c:
        if db.query(Category).count() <= 1:
            return settings_categories(request, admin, db, error="Minimal harus tersedia satu kategori")
        if db.query(DailyTask).filter(DailyTask.category == c.name).count():
            return settings_categories(request, admin, db, error="Kategori masih digunakan oleh tugas dan tidak dapat dihapus")
        db.delete(c); db.commit()
    return RedirectResponse("/settings/categories", status_code=302)

@app.get("/settings/statuses", response_class=HTMLResponse)
def settings_statuses(request: Request, admin=Depends(require_settings), db: Session = Depends(get_db), q: str="", page: int=1, error: str=""):
    query = db.query(TaskStatus)
    if q:
        query = query.filter(TaskStatus.name.ilike(f"%{q}%"))
    page = max(page, 1)
    per_page = 10
    total = query.count()
    pages = (total + per_page - 1) // per_page
    if pages and page > pages:
        page = pages
    items = query.order_by(TaskStatus.created_at.desc()).offset((page-1)*per_page).limit(per_page).all()
    return templates.TemplateResponse(request, "settings/statuses.html", {
        "user": admin, "items": items, "total": total, "q": q, "page": page, "pages": pages, "error": error,
    })

@app.post("/settings/statuses/new")
def settings_status_create(request: Request, admin=Depends(require_settings), db: Session = Depends(get_db), name: str=Form(...), color: str=Form("#6366f1")):
    name = name.strip()
    slug = name.lower().replace(" ", "-")
    if not name or db.query(TaskStatus).filter((TaskStatus.slug==slug) | (TaskStatus.name.ilike(name))).first():
        return settings_statuses(request, admin, db, error="Nama status kosong atau sudah digunakan")
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise HTTPException(status_code=400, detail="Warna status tidak valid")
    db.add(TaskStatus(name=name, slug=slug, color=color))
    db.commit()
    return RedirectResponse("/settings/statuses", status_code=302)

@app.post("/settings/statuses/{sid}/delete")
def settings_status_delete(request: Request, sid: int, admin=Depends(require_settings), db: Session = Depends(get_db)):
    s = db.get(TaskStatus, sid)
    if s:
        if db.query(TaskStatus).count() <= 1:
            return settings_statuses(request, admin, db, error="Minimal harus tersedia satu status")
        if db.query(DailyTask).filter(DailyTask.status == s.name).count():
            return settings_statuses(request, admin, db, error="Status masih digunakan oleh tugas dan tidak dapat dihapus")
        db.delete(s); db.commit()
    return RedirectResponse("/settings/statuses", status_code=302)

def render_logo_settings(request: Request, admin, error: str="", status_code: int=200):
    return templates.TemplateResponse(request, "settings/logo.html", {
        "user": admin, "logo_url": current_logo_url(), "error": error,
    }, status_code=status_code)

@app.get("/settings/logo", response_class=HTMLResponse)
def settings_logo_page(request: Request, admin=Depends(require_settings)):
    return render_logo_settings(request, admin)

@app.post("/settings/logo", response_class=HTMLResponse)
def settings_logo_upload(request: Request, admin=Depends(require_settings), logo: UploadFile=File(...)):
    max_size = 2 * 1024 * 1024
    content = logo.file.read(max_size + 1)
    if not content:
        return render_logo_settings(request, admin, "Pilih file logo terlebih dahulu.", 400)
    if len(content) > max_size:
        return render_logo_settings(request, admin, "Ukuran logo maksimal 2 MB.", 400)

    from PIL import Image, ImageOps, UnidentifiedImageError
    try:
        image = Image.open(BytesIO(content))
        if image.format not in ("PNG", "JPEG", "WEBP"):
            return render_logo_settings(request, admin, "Format yang didukung: PNG, JPG, atau WEBP.", 400)
        if image.width * image.height > 20_000_000:
            return render_logo_settings(request, admin, "Resolusi logo terlalu besar.", 400)
        image.load()
        image = ImageOps.exif_transpose(image)
        mode = "RGBA" if image.mode in ("RGBA", "LA") or "transparency" in image.info else "RGB"
        image = image.convert(mode)
        normalized = BytesIO()
        image.save(normalized, format="PNG", optimize=True)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        return render_logo_settings(request, admin, "File tidak dapat dibaca sebagai gambar yang valid.", 400)

    LOGO_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = LOGO_PATH.with_name(".logo-upload.png")
    temporary_path.write_bytes(normalized.getvalue())
    temporary_path.replace(LOGO_PATH)
    return RedirectResponse("/settings/logo", status_code=303)
