"""ฟังก์ชันช่วยเหลือที่ใช้ร่วมกัน (เวลา, วันที่ไทย, อัปโหลดภาพ, Activity Log)"""
import uuid
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlparse

from flask import current_app, has_request_context, request, url_for
from flask_login import current_user
from PIL import Image

# ป้องกันไฟล์ภาพขนาดใหญ่ผิดปกติ (Decompression Bomb)
Image.MAX_IMAGE_PIXELS = 25_000_000

_FORMAT_EXT = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}


def now() -> datetime:
    """เวลาปัจจุบัน (ตัดไมโครวินาที)"""
    return datetime.now().replace(microsecond=0)


def today() -> date:
    return date.today()


def thai_date(value, with_time=False) -> str:
    """แสดงวันที่แบบ วว/ดด/ปปปป (พ.ศ.)"""
    if not value:
        return "-"
    text = f"{value.day:02d}/{value.month:02d}/{value.year + 543}"
    if with_time and isinstance(value, datetime):
        text += f" {value:%H:%M}"
    return text


def money(value) -> str:
    return f"{Decimal(value or 0):,.2f}"


def escape_like(text: str) -> str:
    """Escape ตัวอักษรพิเศษของ LIKE (ใช้คู่กับ escape='\\\\')"""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def like_pattern(text: str) -> str:
    return f"%{escape_like(text.strip())}%"


def safe_next_url(target):
    """อนุญาตเฉพาะ URL ภายในเว็บไซต์เดียวกัน เพื่อป้องกัน Open Redirect"""
    if not target:
        return None
    parsed = urlparse(target)
    if parsed.scheme or parsed.netloc or not target.startswith("/") or target.startswith("//"):
        return None
    return target


def log_activity(action: str, detail: str = None, commit: bool = False):
    """บันทึกกิจกรรมของระบบ"""
    from ..extensions import db
    from ..models.activity import ActivityLog

    user_id = current_user.id if current_user and current_user.is_authenticated else None
    ip = request.remote_addr if request else None
    db.session.add(ActivityLog(user_id=user_id, action=action, detail=detail, ip_address=ip))
    if commit:
        db.session.commit()


def upload_dir(subfolder: str) -> Path:
    path = Path(current_app.config["UPLOAD_FOLDER"]) / subfolder
    path.mkdir(parents=True, exist_ok=True)
    return path


def save_image(file_storage, subfolder: str, max_px: int = 900) -> str:
    """ตรวจสอบและบันทึกภาพอัปโหลด คืนชื่อไฟล์ใหม่ (สุ่มชื่อใหม่เสมอ)

    ตรวจทั้งนามสกุลและเนื้อไฟล์จริงด้วย Pillow แล้วบันทึกใหม่ (re-encode)
    เพื่อกำจัดข้อมูลแฝงที่อาจเป็นอันตราย
    """
    filename = file_storage.filename or ""
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in current_app.config["ALLOWED_IMAGE_EXTENSIONS"]:
        raise ValueError("รองรับเฉพาะไฟล์ภาพ JPG, PNG หรือ WEBP")
    try:
        probe = Image.open(file_storage.stream)
        probe.verify()
        file_storage.stream.seek(0)
        image = Image.open(file_storage.stream)
        fmt = image.format
        if fmt not in _FORMAT_EXT:
            raise ValueError
        image.load()
    except Exception:
        raise ValueError("ไฟล์ภาพไม่ถูกต้องหรือเสียหาย")
    if fmt == "JPEG" and image.mode != "RGB":
        image = image.convert("RGB")
    image.thumbnail((max_px, max_px))
    name = f"{uuid.uuid4().hex}.{_FORMAT_EXT[fmt]}"
    image.save(upload_dir(subfolder) / name)
    return name


def delete_upload(subfolder: str, filename: str):
    if not filename:
        return
    path = upload_dir(subfolder) / Path(filename).name
    if path.is_file():
        path.unlink()


def safe_url(endpoint: str, **values):
    """สร้าง URL เฉพาะเมื่ออยู่ใน Request (ถ้าไม่ใช่ คืน None เพื่อไม่ให้เกิดข้อผิดพลาด)"""
    if not has_request_context():
        return None
    return url_for(endpoint, **values)
