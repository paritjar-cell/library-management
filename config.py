
import os
import tempfile
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

# ตำแหน่งโฟลเดอร์หลักของโปรเจกต์
BASE_DIR = Path(__file__).resolve().parent

# โหลด .env ตั้งแต่ตอน import เพื่อให้ค่าด้านล่างอ่านได้ถูกต้องเสมอ
load_dotenv(BASE_DIR / ".env")

DEFAULT_SECRET_KEY = "dev-only-change-this-secret-key"


class Config:

    # กุญแจสำหรับรักษาความปลอดภัยของ Session
    SECRET_KEY = os.getenv("SECRET_KEY", DEFAULT_SECRET_KEY)

    # กำหนดตำแหน่งฐานข้อมูล SQLite
    SQLALCHEMY_DATABASE_URI = os.getenv(
        "DATABASE_URL",
        f"sqlite:///{BASE_DIR / 'instance' / 'library.db'}"
    )

    # ปิดการแจ้งเตือนเมื่อมีการเปลี่ยนแปลงฐานข้อมูล
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # ตั้งค่าความปลอดภัยของ Cookie
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    # เปิดเป็น 1 เมื่อ Deploy ผ่าน HTTPS
    SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "0") == "1"
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)
    WTF_CSRF_TIME_LIMIT = None  # Token ใช้ได้ตลอดอายุ Session

    # การอัปโหลดไฟล์ (จำกัดขนาด 3 MB)
    UPLOAD_FOLDER = str(BASE_DIR / "app" / "static" / "uploads")
    MAX_CONTENT_LENGTH = 3 * 1024 * 1024
    ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}

    # จำนวนรายการต่อหน้า
    ITEMS_PER_PAGE = 10


class TestConfig(Config):
    TESTING = True
    SECRET_KEY = "test-secret-key"
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    WTF_CSRF_ENABLED = False
    UPLOAD_FOLDER = str(Path(tempfile.gettempdir()) / "library_test_uploads")
    SERVER_NAME = None
