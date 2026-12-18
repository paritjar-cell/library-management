
import os

from flask import Flask
from dotenv import load_dotenv

from .extensions import db, login_manager, csrf


def create_app():

    # โหลดค่าจากไฟล์ .env
    load_dotenv()

    # สร้าง Flask Application
    app = Flask(__name__, instance_relative_config=True)

    # สร้างโฟลเดอร์ instance หากยังไม่มี
    os.makedirs(app.instance_path, exist_ok=True)

    # โหลดการตั้งค่าจาก config.py
    app.config.from_object("config.Config")

    # เชื่อมต่อฐานข้อมูล
    db.init_app(app)

    # เชื่อมต่อระบบ Login
    login_manager.init_app(app)

    # กำหนดวิธีโหลดผู้ใช้งานจาก Session
    @login_manager.user_loader
    def load_user(user_id):

        # รอเชื่อมต่อ User Model ในขั้นตอน Authentication
        return None

    # เชื่อมต่อระบบป้องกัน CSRF
    csrf.init_app(app)

    # กำหนดชื่อเว็บไซต์
    app.config["APP_NAME"] = "Library Management System"

    # หน้าแรกของเว็บไซต์
    @app.route("/")
    def home():
        from flask import render_template
        return render_template("dashboard/index.html")

    return app
