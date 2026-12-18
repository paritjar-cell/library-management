
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_wtf.csrf import CSRFProtect
from flask_migrate import Migrate

# สร้างตัวจัดการฐานข้อมูล
db = SQLAlchemy()

# สร้างระบบจัดการ Login
login_manager = LoginManager()
login_manager.login_view = "auth.login"
login_manager.login_message = "กรุณาเข้าสู่ระบบก่อนใช้งาน"
login_manager.login_message_category = "warning"
login_manager.session_protection = "strong"

# สร้างระบบป้องกัน CSRF
csrf = CSRFProtect()

# ระบบจัดการ Database Migration (render_as_batch จำเป็นสำหรับ SQLite)
migrate = Migrate(render_as_batch=True)
