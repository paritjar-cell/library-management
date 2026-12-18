from decimal import Decimal, InvalidOperation

from flask import g

from ..extensions import db
from ..utils.helpers import now

DEFAULTS = {
    "school_name": "โรงเรียนตัวอย่าง",
    "library_name": "ห้องสมุดโรงเรียน",
    "library_address": "",
    "library_phone": "",
    "library_email": "",
    "library_hours": "จันทร์-ศุกร์ 08:30-16:30 น.",
    "logo": "",
    "max_books_student": "3",
    "max_books_teacher": "10",
    "max_books_staff": "5",
    "loan_days_student": "7",
    "loan_days_teacher": "30",
    "loan_days_staff": "14",
    "fine_per_day": "5",
    "block_on_unpaid_fines": "1",
    "reservation_hold_days": "3",
    "due_soon_days": "2",
}


class SystemSetting(db.Model):
    __tablename__ = "system_settings"

    key = db.Column(db.String(60), primary_key=True)
    value = db.Column(db.Text, nullable=False, default="")
    created_at = db.Column(db.DateTime, nullable=False, default=now)
    updated_at = db.Column(db.DateTime, nullable=False, default=now, onupdate=now)

    @classmethod
    def _cache(cls):
        # แคชค่าตั้งค่าไว้ใน Request เดียว ลดจำนวน Query
        if not hasattr(g, "_settings_cache"):
            stored = {s.key: s.value for s in cls.query.all()}
            g._settings_cache = {**DEFAULTS, **stored}
        return g._settings_cache

    @classmethod
    def get(cls, key, default=None):
        return cls._cache().get(key, DEFAULTS.get(key, default))

    @classmethod
    def get_int(cls, key, default=0):
        try:
            return int(cls.get(key))
        except (TypeError, ValueError):
            return default

    @classmethod
    def get_decimal(cls, key, default="0"):
        try:
            return Decimal(str(cls.get(key)))
        except (InvalidOperation, TypeError):
            return Decimal(default)

    @classmethod
    def get_bool(cls, key):
        return str(cls.get(key)) in ("1", "true", "True")

    @classmethod
    def set(cls, key, value):
        row = db.session.get(cls, key)
        if row is None:
            db.session.add(cls(key=key, value=str(value)))
        else:
            row.value = str(value)
        if hasattr(g, "_settings_cache"):
            del g._settings_cache

    @classmethod
    def seed_defaults(cls):
        """เพิ่มค่าเริ่มต้นที่ยังไม่มีในฐานข้อมูล"""
        existing = {s.key for s in cls.query.all()}
        for key, value in DEFAULTS.items():
            if key not in existing:
                db.session.add(cls(key=key, value=value))
        db.session.commit()
