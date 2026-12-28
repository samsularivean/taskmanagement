from app.database import SessionLocal, engine, Base
from app.models import User
from passlib.context import CryptContext
Base.metadata.create_all(bind=engine)
pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")
db = SessionLocal()
if not db.query(User).filter(User.username=="admin").first():
    db.add(User(username="admin", email="admin@example.com", password_hash=pwd.hash("admin123"), role="admin"))
    db.commit()
    print("Seeded admin / admin123")
else:
    admin = db.query(User).filter(User.username=="admin").first()
    if admin:
        admin.role = "admin"
        db.commit()
        print("Admin role ensured: admin")
db.close()

