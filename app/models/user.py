from datetime import timedelta

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from ..constants import ROLE_ADMIN, STAFF_ROLES
from ..extensions import db, login_manager
from ..utils.helpers import now
from .mixins import TimestampMixin

MAX_FAILED_ATTEMPTS = 5
LOCK_MINUTES = 5


class User(UserMixin, TimestampMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), nullable=False, unique=True, index=True)
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(120), unique=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="member", index=True)
    is_enabled = db.Column(db.Boolean, nullable=False, default=True)
    must_change_password = db.Column(db.Boolean, nullable=False, default=False)
    failed_attempts = db.Column(db.Integer, nullable=False, default=0)
    locked_until = db.Column(db.DateTime)
    last_login_at = db.Column(db.DateTime)
    member_id = db.Column(
        db.Integer, db.ForeignKey("members.id", ondelete="SET NULL"), unique=True
    )

    member = db.relationship("Member", back_populates="user")
    notifications = db.relationship(
        "Notification", back_populates="user", cascade="all, delete-orphan"
    )

    # Flask-Login ใช้ is_active เพื่อตัดสินว่าบัญชีใช้งานได้หรือไม่
    @property
    def is_active(self):
        return self.is_enabled

    @property
    def is_admin(self):
        return self.role == ROLE_ADMIN

    @property
    def is_staff(self):
        return self.role in STAFF_ROLES

    @property
    def is_locked(self):
        return bool(self.locked_until and self.locked_until > now())

    def set_password(self, password: str):
        # เก็บเฉพาะค่า Hash (PBKDF2/scrypt ของ Werkzeug) ห้ามเก็บ Plain Text
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    def register_failed_login(self):
        self.failed_attempts = (self.failed_attempts or 0) + 1
        if self.failed_attempts >= MAX_FAILED_ATTEMPTS:
            self.locked_until = now() + timedelta(minutes=LOCK_MINUTES)
            self.failed_attempts = 0

    def register_successful_login(self):
        self.failed_attempts = 0
        self.locked_until = None
        self.last_login_at = now()

    def __repr__(self):
        return f"<User {self.username}>"


# กำหนดวิธีโหลดผู้ใช้งานจาก Session
@login_manager.user_loader
def load_user(user_id):
    try:
        return db.session.get(User, int(user_id))
    except (TypeError, ValueError):
        return None
