from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy import func
from werkzeug.security import check_password_hash

from ..extensions import db
from ..forms import ChangePasswordForm, LoginForm, ProfileForm, clean_str
from ..models import User
from ..services.notifications import refresh_due_notifications
from ..utils.helpers import log_activity, safe_next_url

bp = Blueprint("auth", __name__)

# ใช้เทียบเวลาเมื่อไม่พบผู้ใช้ เพื่อลดการเดาชื่อผู้ใช้จากความเร็วตอบกลับ
_DUMMY_HASH = "scrypt:32768:8:1$dummy$" + "0" * 128


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))
    form = LoginForm()
    if form.validate_on_submit():
        username = form.username.data.strip()
        user = User.query.filter(func.lower(User.username) == username.lower()).first()
        error = "ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง"
        if user is None:
            check_password_hash(_DUMMY_HASH, form.password.data)
        elif user.is_locked:
            error = "บัญชีถูกล็อกชั่วคราวเนื่องจากกรอกรหัสผ่านผิดหลายครั้ง กรุณาลองใหม่ภายหลัง"
        elif not user.check_password(form.password.data):
            user.register_failed_login()
            log_activity("login_failed", f"username={username}")
            db.session.commit()
        elif not user.is_enabled:
            error = "บัญชีนี้ถูกปิดใช้งาน กรุณาติดต่อผู้ดูแลระบบ"
        else:
            user.register_successful_login()
            session.clear()
            login_user(user, remember=False)
            session.permanent = True
            log_activity("login", f"เข้าสู่ระบบ: {user.username}")
            db.session.commit()
            refresh_due_notifications()
            if user.must_change_password:
                return redirect(url_for("auth.change_password"))
            return redirect(safe_next_url(request.args.get("next")) or url_for("dashboard.index"))
        flash(error, "danger")
    return render_template("auth/login.html", form=form), (400 if form.errors else 200)


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    log_activity("logout", f"ออกจากระบบ: {current_user.username}", commit=True)
    logout_user()
    session.clear()
    flash("ออกจากระบบเรียบร้อยแล้ว", "success")
    return redirect(url_for("auth.login"))


@bp.route("/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    form = ChangePasswordForm()
    if form.validate_on_submit():
        if not current_user.check_password(form.current_password.data):
            form.current_password.errors.append("รหัสผ่านปัจจุบันไม่ถูกต้อง")
        elif form.current_password.data == form.new_password.data:
            form.new_password.errors.append("รหัสผ่านใหม่ต้องไม่ซ้ำกับรหัสผ่านเดิม")
        else:
            current_user.set_password(form.new_password.data)
            current_user.must_change_password = False
            log_activity("change_password", f"เปลี่ยนรหัสผ่าน: {current_user.username}")
            db.session.commit()
            flash("เปลี่ยนรหัสผ่านเรียบร้อยแล้ว", "success")
            return redirect(url_for("dashboard.index"))
    return render_template("auth/change_password.html", form=form)


@bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    form = ProfileForm(obj=current_user, user=current_user)
    if form.validate_on_submit():
        current_user.full_name = form.full_name.data.strip()
        current_user.email = clean_str(form.email.data)
        log_activity("update_profile", f"แก้ไขโปรไฟล์: {current_user.username}")
        db.session.commit()
        flash("บันทึกข้อมูลส่วนตัวเรียบร้อยแล้ว", "success")
        return redirect(url_for("auth.profile"))
    return render_template("auth/profile.html", form=form)
