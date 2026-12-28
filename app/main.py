from fastapi import FastAPI, Request, Depends, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from itsdangerous import URLSafeSerializer
from passlib.context import CryptContext
from .config import settings
from .database import get_db, engine, Base
from .models import User, DailyTask, TaskWorkflow, AuditLog
import os

Base.metadata.create_all(bind=engine)
app = FastAPI(title="Task Management")
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")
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
    status_counts = {
        "Backlog": db.query(DailyTask).filter(DailyTask.status=="Backlog").count(),
        "To Do": db.query(DailyTask).filter(DailyTask.status=="To Do").count(),
        "In Progress": db.query(DailyTask).filter(DailyTask.status=="In Progress").count(),
        "Review": db.query(DailyTask).filter(DailyTask.status=="Review").count(),
        "Done": db.query(DailyTask).filter(DailyTask.status=="Done").count(),
        "Blocked": db.query(DailyTask).filter(DailyTask.status=="Blocked").count(),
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
    })

# Tasks CRUD
@app.get("/tasks", response_class=HTMLResponse)
def tasks_list(request: Request, user=Depends(current_user), db: Session = Depends(get_db), q: str="", status: str="", priority: str="", category: str="", date_from: str="", date_to: str="", page: int=1):
    if not user: return RedirectResponse("/login", status_code=302)
    query = db.query(DailyTask)
    if user.role != "admin":
        query = query.filter(DailyTask.user_id==user.id)
    if q: query = query.filter(DailyTask.title.ilike(f"%{q}%"))
    if status: query = query.filter(DailyTask.status==status)
    if priority: query = query.filter(DailyTask.priority==priority)
    if category: query = query.filter(DailyTask.category==category)
    from datetime import date
    from_date = date.fromisoformat(date_from) if date_from else None
    to_date = date.fromisoformat(date_to) if date_to else None
    if from_date: query = query.filter(DailyTask.due_date >= from_date)
    if to_date: query = query.filter(DailyTask.due_date <= to_date)
    page = max(page, 1)
    per_page=10
    total=query.count()
    tasks = query.order_by(DailyTask.created_at.desc()).offset((page-1)*per_page).limit(per_page).all()
    pages=(total+per_page-1)//per_page
    if pages and page > pages:
        page = pages
        tasks = query.order_by(DailyTask.created_at.desc()).offset((page-1)*per_page).limit(per_page).all()
    return templates.TemplateResponse(request, "tasks_list.html", {
        "user": user, "tasks": tasks, "q": q, "status": status,
        "priority": priority, "category": category, "date_from": date_from,
        "date_to": date_to, "page": page, "pages": pages, "total": total,
    })

@app.get("/tasks/new", response_class=HTMLResponse)
def task_new(request: Request, user=Depends(current_user)):
    if not user: return RedirectResponse("/login", status_code=302)
    return templates.TemplateResponse(request, "task_form.html", {"user": user, "task": None})

@app.post("/tasks/new")
def task_create(request: Request, user=Depends(current_user), db: Session = Depends(get_db),
    title: str=Form(...), description: str=Form(""), category: str=Form("Operasional"),
    priority: str=Form("Medium"), status: str=Form("To Do"), progress: int=Form(0),
    start_date: str=Form(""), due_date: str=Form(""), task_code: str=Form("")):
    if not user: return RedirectResponse("/login", status_code=302)
    from datetime import date
    year = __import__('datetime').datetime.now().year
    code = task_code.strip() if task_code else f"TSK-{year}-{db.query(DailyTask).count()+1:03d}"
    if db.query(DailyTask).filter(DailyTask.task_code == code).first():
        suffix = db.query(DailyTask).count() + 1
        code = f"TSK-{year}-{suffix:03d}"
        while db.query(DailyTask).filter(DailyTask.task_code == code).first():
            suffix += 1
            code = f"TSK-{year}-{suffix:03d}"
    t = DailyTask(user_id=user.id, task_code=code, title=title, description=description, category=category,
        priority=priority, status=status, progress=(100 if status=="Done" else max(0, min(progress, 100))),
        start_date=date.fromisoformat(start_date) if start_date else None,
        due_date=date.fromisoformat(due_date) if due_date else None)
    db.add(t); db.commit(); db.refresh(t)
    db.add(TaskWorkflow(task_id=t.id, step_name="Created", from_status=None, to_status=status, note="Task created", updated_by=user.id))
    db.commit()
    return RedirectResponse("/tasks", status_code=302)

@app.get("/tasks/{tid}", response_class=HTMLResponse)
def task_detail(request: Request, tid: int, user=Depends(current_user), db: Session = Depends(get_db)):
    if not user: return RedirectResponse("/login", status_code=302)
    t = db.get(DailyTask, tid)
    if not t or (t.user_id != user.id and user.role != "admin"): raise HTTPException(404)
    return templates.TemplateResponse(request, "task_detail.html", {"user": user, "task": t})

@app.get("/tasks/{tid}/edit", response_class=HTMLResponse)
def task_edit_page(request: Request, tid: int, user=Depends(current_user), db: Session = Depends(get_db)):
    if not user: return RedirectResponse("/login", status_code=302)
    t = db.get(DailyTask, tid)
    if not t or (t.user_id != user.id and user.role != "admin"): raise HTTPException(404)
    return templates.TemplateResponse(request, "task_form.html", {"user": user, "task": t})

@app.post("/tasks/{tid}/edit")
def task_update(request: Request, tid: int, user=Depends(current_user), db: Session = Depends(get_db),
    title: str=Form(...), description: str=Form(""), category: str=Form("Operasional"),
    priority: str=Form("Medium"), status: str=Form("To Do"), progress: int=Form(0),
    start_date: str=Form(""), due_date: str=Form("")):
    if not user: return RedirectResponse("/login", status_code=302)
    t = db.get(DailyTask, tid)
    if not t or (t.user_id != user.id and user.role != "admin"): raise HTTPException(404)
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
def users_list(request: Request, admin=Depends(require_admin), db: Session = Depends(get_db), q: str="", page: int=1):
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
        "page": page, "pages": pages,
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

@app.post("/users/{uid}/delete")
def user_delete(request: Request, admin=Depends(require_admin), uid: int, db: Session = Depends(get_db)):
    u = db.get(User, uid)
    if u and u.id != admin.id:
        db.delete(u); db.commit()
    return RedirectResponse("/users", status_code=302)
