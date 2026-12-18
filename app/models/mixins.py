from ..extensions import db
from ..utils.helpers import now


class TimestampMixin:
    """เพิ่มคอลัมน์ created_at / updated_at ให้ทุกตารางที่ใช้งาน"""
    created_at = db.Column(db.DateTime, nullable=False, default=now)
    updated_at = db.Column(db.DateTime, nullable=False, default=now, onupdate=now)
