from sqlalchemy import Column, Integer, String, Text, DateTime, Date, ForeignKey, Enum as SAEnum
from sqlalchemy.orm import relationship
from datetime import datetime
import enum
from .database import Base

class Priority(str, enum.Enum):
    LOW="Low"; MEDIUM="Medium"; HIGH="High"; URGENT="Urgent"
class Status(str, enum.Enum):
    BACKLOG="Backlog"; TODO="To Do"; IN_PROGRESS="In Progress"; REVIEW="Review"; DONE="Done"; BLOCKED="Blocked"

class Role(str, enum.Enum):
    ADMIN="admin"; USER="user"

class Category(Base):
    __tablename__="categories"
    id=Column(Integer,primary_key=True)
    name=Column(String(80),unique=True,nullable=False)
    slug=Column(String(80),unique=True,nullable=False)
    color=Column(String(20),default="#7c3aed")
    created_at=Column(DateTime,default=datetime.utcnow)

class TaskStatus(Base):
    __tablename__="task_statuses"
    id=Column(Integer,primary_key=True)
    name=Column(String(80),unique=True,nullable=False)
    slug=Column(String(80),unique=True,nullable=False)
    color=Column(String(20),default="#6366f1")
    created_at=Column(DateTime,default=datetime.utcnow)

class User(Base):
    __tablename__="users"
    id=Column(Integer,primary_key=True)
    username=Column(String(50),unique=True,nullable=False)
    email=Column(String(120),unique=True,nullable=False)
    password_hash=Column(String(255),nullable=False)
    role=Column(String(20),default="user")
    created_at=Column(DateTime,default=datetime.utcnow)
    tasks=relationship("DailyTask",back_populates="owner",cascade="all,delete-orphan")

class AuditLog(Base):
    __tablename__="audit_logs"
    id=Column(Integer,primary_key=True)
    user_id=Column(Integer,ForeignKey("users.id",ondelete="SET NULL"),nullable=True)
    action=Column(String(100),nullable=False)
    detail=Column(Text)
    created_at=Column(DateTime,default=datetime.utcnow)

class DailyTask(Base):
    __tablename__="daily_tasks"
    id=Column(Integer,primary_key=True)
    user_id=Column(Integer,ForeignKey("users.id",ondelete="CASCADE"),nullable=False)
    task_code=Column(String(40),unique=True,nullable=False)
    title=Column(String(200),nullable=False)
    description=Column(Text)
    category=Column(String(60),default="Operasional")
    priority=Column(String(20),default="Medium")
    status=Column(String(20),default="To Do")
    progress=Column(Integer,default=0)
    start_date=Column(Date)
    due_date=Column(Date)
    completed_at=Column(DateTime,nullable=True)
    created_at=Column(DateTime,default=datetime.utcnow)
    updated_at=Column(DateTime,default=datetime.utcnow,onupdate=datetime.utcnow)
    owner=relationship("User",back_populates="tasks")
    workflows=relationship("TaskWorkflow",back_populates="task",cascade="all,delete-orphan")

class TaskWorkflow(Base):
    __tablename__="task_workflows"
    id=Column(Integer,primary_key=True)
    task_id=Column(Integer,ForeignKey("daily_tasks.id",ondelete="CASCADE"),nullable=False)
    step_name=Column(String(120),nullable=False)
    from_status=Column(String(20))
    to_status=Column(String(20))
    note=Column(Text)
    updated_by=Column(Integer,ForeignKey("users.id",ondelete="SET NULL"),nullable=True)
    created_at=Column(DateTime,default=datetime.utcnow)
    task=relationship("DailyTask",back_populates="workflows")
