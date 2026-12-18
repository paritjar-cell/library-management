
import os
import sqlite3

from dotenv import load_dotenv
from flask import Flask, redirect, render_template, request, url_for
from flask_login import current_user
from flask_wtf.csrf import CSRFError
from sqlalchemy import event
from sqlalchemy.engine import Engine

from .extensions import csrf, db, login_manager, migrate


@event.listens_for(Engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, _record):
    """SQLite ไม่บังคับ Foreign Key โดยค่าเริ่มต้น ต้องเปิดเองทุกการเชื่อมต่อ"""
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def create_app(config_object="config.Config"):

    # โหลดค่าจากไฟล์ .env
    load_dotenv()

    # สร้าง Flask Application
    app = Flask(__name__, instance_relative_config=True)

    # สร้างโฟลเดอร์ instance หากยังไม่มี
    os.makedirs(app.instance_path, exist_ok=True)

    # โหลดการตั้งค่าจาก config.py
    app.config.from_object(config_object)

    from config import DEFAULT_SECRET_KEY
    if app.config["SECRET_KEY"] == DEFAULT_SECRET_KEY and not app.config.get("TESTING"):
        app.logger.warning("กำลังใช้ SECRET_KEY ค่าเริ่มต้น กรุณากำหนดใน .env ก่อนใช้งานจริง")

    # เชื่อมต่อส่วนเสริมเข้ากับ Flask
    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)
    migrate.init_app(app, db)

    # กำหนดชื่อเว็บไซต์
    app.config["APP_NAME"] = "Library Management System"

    # โหลดโมเดลทั้งหมด (รวม user_loader ของ Flask-Login)
    from . import models  # noqa: F401

    register_blueprints(app)
    register_template_helpers(app)
    register_request_hooks(app)
    register_error_handlers(app)

    from .cli import register_cli
    register_cli(app)

    return app


def register_blueprints(app):
    from .routes import (
        auth, books, borrowing, dashboard, fines, members, notifications,
        reports, reservations, settings,
    )
    for module in (
        auth, dashboard, books, members, borrowing, fines, reservations,
        notifications, reports, settings,
    ):
        app.register_blueprint(module.bp)


def register_template_helpers(app):
    from .constants import LABELS
    from .models import Notification, SystemSetting
    from .utils.helpers import money, thai_date

    app.jinja_env.filters["thdate"] = thai_date
    app.jinja_env.filters["money"] = money

    @app.context_processor
    def inject_globals():
        unread = 0
        if current_user.is_authenticated:
            unread = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()
        school = SystemSetting.get("school_name") if _db_ready() else ""
        return {
            "LABELS": LABELS,
            "unread_count": unread,
            "school_name": school,
            "library_name": SystemSetting.get("library_name"),
            "logo_file": SystemSetting.get("logo") if _db_ready() else "",
            "page_url": _page_url,
        }


def _db_ready():
    return True


def _page_url(page):
    """สร้าง URL ของหน้าที่ต้องการโดยคงตัวกรอง/คำค้นเดิมไว้"""
    args = request.args.to_dict()
    args["page"] = page
    return url_for(request.endpoint, **{**request.view_args, **args})


def register_request_hooks(app):

    @app.before_request
    def force_password_change():
        """ผู้ใช้ที่ถูกบังคับเปลี่ยนรหัสผ่าน (เช่น บัญชีเริ่มต้น) ต้องเปลี่ยนก่อนใช้งานส่วนอื่น"""
        if (
            current_user.is_authenticated
            and current_user.must_change_password
            and request.endpoint
            and request.endpoint not in ("auth.change_password", "auth.logout", "static")
        ):
            return redirect(url_for("auth.change_password"))

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        return response


def register_error_handlers(app):

    def render_error(code, title, message):
        return render_template("errors/error.html", code=code, title=title, message=message), code

    @app.errorhandler(400)
    def bad_request(_e):
        return render_error(400, "คำขอไม่ถูกต้อง", "ข้อมูลที่ส่งมาไม่ถูกต้อง กรุณาลองใหม่อีกครั้ง")

    @app.errorhandler(CSRFError)
    def csrf_error(_e):
        return render_error(400, "แบบฟอร์มหมดอายุ", "เซสชันของแบบฟอร์มไม่ถูกต้องหรือหมดอายุ กรุณารีเฟรชหน้าแล้วลองใหม่")

    @app.errorhandler(403)
    def forbidden(_e):
        return render_error(403, "ไม่มีสิทธิ์เข้าถึง", "คุณไม่มีสิทธิ์ใช้งานหน้านี้")

    @app.errorhandler(404)
    def not_found(_e):
        return render_error(404, "ไม่พบหน้าที่ต้องการ", "หน้าที่คุณเรียกอาจถูกย้ายหรือไม่มีอยู่ในระบบ")

    @app.errorhandler(413)
    def too_large(_e):
        return render_error(413, "ไฟล์มีขนาดใหญ่เกินไป", "ขนาดไฟล์ที่อัปโหลดต้องไม่เกิน 3 MB")

    @app.errorhandler(500)
    def server_error(_e):
        db.session.rollback()
        return render_error(500, "ระบบขัดข้อง", "เกิดข้อผิดพลาดภายในระบบ กรุณาลองใหม่หรือติดต่อผู้ดูแล")
