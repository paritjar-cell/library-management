"""คำสั่ง Command Line: flask init-db / flask create-admin"""
import os
import secrets

import click
from flask import current_app
from flask_migrate import upgrade
from sqlalchemy import inspect

from .constants import ROLE_ADMIN
from .extensions import db
from .models import SystemSetting, User


def create_admin_user(username="admin", password=None, full_name="ผู้ดูแลระบบ"):
    """สร้างบัญชีผู้ดูแล คืนค่า (user, รหัสผ่านที่สร้างให้ หรือ None ถ้าผู้เรียกกำหนดเอง)"""
    generated = None
    if not password:
        generated = secrets.token_urlsafe(9)
        password = generated
    user = User(
        username=username, full_name=full_name, role=ROLE_ADMIN,
        is_enabled=True, must_change_password=True,  # บังคับเปลี่ยนรหัสผ่านเมื่อเข้าระบบครั้งแรก
    )
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return user, generated


def init_database(app=None):
    """สร้าง/อัปเกรดตารางด้วย Migration แล้วเตรียมค่าตั้งต้นและบัญชีผู้ดูแล"""
    app = app or current_app
    migrations_dir = os.path.join(app.root_path, "..", "migrations")
    if os.path.isdir(migrations_dir):
        upgrade(directory=migrations_dir)
    else:
        db.create_all()
    SystemSetting.seed_defaults()
    if not inspect(db.engine).has_table("users") or User.query.count() == 0:
        env_password = os.getenv("ADMIN_PASSWORD")
        user, generated = create_admin_user(password=env_password)
        click.echo("=" * 60)
        click.echo("สร้างบัญชีผู้ดูแลระบบเริ่มต้นแล้ว")
        click.echo(f"  ชื่อผู้ใช้ : {user.username}")
        if generated:
            click.echo(f"  รหัสผ่าน   : {generated}   (แสดงครั้งเดียว โปรดจดไว้)")
        else:
            click.echo("  รหัสผ่าน   : ตามค่า ADMIN_PASSWORD ใน .env")
        click.echo("  ระบบจะบังคับให้เปลี่ยนรหัสผ่านเมื่อเข้าสู่ระบบครั้งแรก")
        click.echo("=" * 60)


def register_cli(app):

    @app.cli.command("init-db")
    def init_db_command():
        """สร้างฐานข้อมูล ค่าตั้งต้น และบัญชีผู้ดูแลเริ่มต้น"""
        init_database(app)
        click.echo("เตรียมฐานข้อมูลเรียบร้อย")

    @app.cli.command("create-admin")
    @click.option("--username", prompt=True)
    @click.option("--full-name", default="ผู้ดูแลระบบ")
    @click.password_option()
    def create_admin_command(username, full_name, password):
        """สร้างบัญชีผู้ดูแลระบบเพิ่ม"""
        if User.query.filter_by(username=username).first():
            raise click.ClickException("ชื่อผู้ใช้นี้มีอยู่แล้ว")
        create_admin_user(username, password, full_name)
        click.echo("สร้างบัญชีผู้ดูแลเรียบร้อย")
