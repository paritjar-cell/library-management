from decimal import Decimal, InvalidOperation

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import or_

from ..constants import MEMBER_TYPES
from ..extensions import db
from ..forms import UserForm, clean_str
from ..models import ActivityLog, Member, SystemSetting, User
from ..services.notifications import flash_success
from ..utils.decorators import admin_required
from ..utils.helpers import delete_upload, like_pattern, log_activity, save_image

bp = Blueprint("settings", __name__, url_prefix="/settings")

TEXT_FIELDS = {
    "school_name": 150, "library_name": 150, "library_address": 300,
    "library_phone": 40, "library_email": 120, "library_hours": 150,
}


def _int_field(name, label, low, high, errors):
    raw = request.form.get(name, "").strip()
    try:
        value = int(raw)
        if not low <= value <= high:
            raise ValueError
        return value
    except ValueError:
        errors.append(f"{label} ต้องเป็นจำนวนเต็มระหว่าง {low}-{high}")
        return None


@bp.route("/", methods=["GET", "POST"])
@admin_required
def general():
    if request.method == "POST":
        errors, values = [], {}
        for key, limit in TEXT_FIELDS.items():
            text = request.form.get(key, "").strip()
            if key == "school_name" and not text:
                errors.append("กรุณากรอกชื่อโรงเรียน/มหาวิทยาลัย")
            if len(text) > limit:
                errors.append(f"ข้อมูล {key} ยาวเกินกำหนด")
            values[key] = text
        for kind, label in MEMBER_TYPES:
            for prefix, text_label, low, high in (
                ("max_books", "จำนวนเล่มที่ยืมได้", 1, 50), ("loan_days", "ระยะเวลายืม (วัน)", 1, 365),
            ):
                key = f"{prefix}_{kind}"
                number = _int_field(key, f"{text_label} ({label})", low, high, errors)
                if number is not None:
                    values[key] = number
        for key, label, low, high in (
            ("reservation_hold_days", "ระยะเวลากันหนังสือให้ผู้จอง (วัน)", 1, 30),
            ("due_soon_days", "แจ้งเตือนก่อนครบกำหนด (วัน)", 0, 30),
        ):
            number = _int_field(key, label, low, high, errors)
            if number is not None:
                values[key] = number
        try:
            rate = Decimal(request.form.get("fine_per_day", "").strip())
            if rate < 0 or rate > 10000:
                raise InvalidOperation
            values["fine_per_day"] = rate.quantize(Decimal("0.01"))
        except InvalidOperation:
            errors.append("อัตราค่าปรับต่อวันต้องเป็นตัวเลขระหว่าง 0-10,000")
        values["block_on_unpaid_fines"] = "1" if request.form.get("block_on_unpaid_fines") else "0"

        logo = request.files.get("logo")
        new_logo = None
        if logo and logo.filename:
            try:
                new_logo = save_image(logo, "logo", max_px=400)
            except ValueError as exc:
                errors.append(str(exc))
        if errors:
            for message in errors:
                flash(message, "danger")
            if new_logo:
                delete_upload("logo", new_logo)
        else:
            if new_logo:
                delete_upload("logo", SystemSetting.get("logo"))
                values["logo"] = new_logo
            elif request.form.get("remove_logo"):
                delete_upload("logo", SystemSetting.get("logo"))
                values["logo"] = ""
            for key, value in values.items():
                SystemSetting.set(key, value)
            log_activity("update_settings", "แก้ไขการตั้งค่าระบบ")
            db.session.commit()
            flash_success("บันทึกการตั้งค่าเรียบร้อยแล้ว")
            return redirect(url_for("settings.general"))
    return render_template("settings/general.html", member_types=MEMBER_TYPES, get=SystemSetting.get)


# ---------- จัดการผู้ใช้งานและสิทธิ์ ----------
def _member_choices(user=None):
    """สมาชิกที่ยังไม่มีบัญชี (และสมาชิกที่เชื่อมกับบัญชีที่กำลังแก้ไข)"""
    linked = {u.member_id for u in User.query.filter(User.member_id.isnot(None)) if not user or u.id != user.id}
    members = Member.query.order_by(Member.member_code).all()
    return [(0, "- ไม่เชื่อม -")] + [
        (m.id, f"{m.member_code} - {m.full_name}") for m in members if m.id not in linked
    ]


def _admin_count(excluding=None):
    query = User.query.filter_by(role="admin", is_enabled=True)
    if excluding:
        query = query.filter(User.id != excluding.id)
    return query.count()


@bp.route("/users")
@admin_required
def users():
    q = request.args.get("q", "").strip()
    page = request.args.get("page", 1, type=int)
    query = User.query
    if q:
        like = like_pattern(q)
        query = query.filter(or_(User.username.ilike(like, escape="\\"), User.full_name.ilike(like, escape="\\")))
    pagination = query.order_by(User.username).paginate(
        page=page, per_page=current_app.config["ITEMS_PER_PAGE"], error_out=False
    )
    return render_template("settings/users.html", pagination=pagination, q=q)


@bp.route("/users/new", methods=["GET", "POST"])
@admin_required
def user_create():
    form = UserForm()
    form.member_id.choices = _member_choices()
    if form.validate_on_submit():
        user = User(
            username=form.username.data.strip(), full_name=form.full_name.data.strip(),
            email=clean_str(form.email.data), role=form.role.data,
            member_id=form.member_id.data or None, is_enabled=form.is_enabled.data,
            must_change_password=True,
        )
        user.set_password(form.password.data)
        db.session.add(user)
        log_activity("create_user", f"สร้างบัญชี {user.username} ({user.role})")
        db.session.commit()
        flash_success(f"สร้างบัญชี {user.username} เรียบร้อยแล้ว (ผู้ใช้ต้องเปลี่ยนรหัสผ่านเมื่อเข้าสู่ระบบครั้งแรก)")
        return redirect(url_for("settings.users"))
    return render_template("settings/user_form.html", form=form, user=None)


@bp.route("/users/<int:user_id>/edit", methods=["GET", "POST"])
@admin_required
def user_edit(user_id):
    user = db.get_or_404(User, user_id)
    form = UserForm(obj=user, user=user)
    form.member_id.choices = _member_choices(user)
    if request.method == "GET":
        form.member_id.data = user.member_id or 0
    if form.validate_on_submit():
        is_self = user.id == current_user.id
        removing_admin = user.role == "admin" and (form.role.data != "admin" or not form.is_enabled.data)
        if removing_admin and (is_self or _admin_count(excluding=user) == 0):
            flash("ไม่สามารถลดสิทธิ์หรือปิดใช้งานผู้ดูแลระบบคนสุดท้าย/บัญชีของตนเองได้", "danger")
        else:
            user.username = form.username.data.strip()
            user.full_name = form.full_name.data.strip()
            user.email = clean_str(form.email.data)
            user.role = form.role.data
            user.member_id = form.member_id.data or None
            user.is_enabled = form.is_enabled.data
            if form.password.data:
                user.set_password(form.password.data)
                user.must_change_password = True
            user.failed_attempts, user.locked_until = 0, None
            log_activity("update_user", f"แก้ไขบัญชี {user.username}")
            db.session.commit()
            flash_success(f"บันทึกบัญชี {user.username} เรียบร้อยแล้ว")
            return redirect(url_for("settings.users"))
    return render_template("settings/user_form.html", form=form, user=user)


@bp.route("/activity")
@admin_required
def activity():
    page = request.args.get("page", 1, type=int)
    pagination = ActivityLog.query.order_by(ActivityLog.created_at.desc(), ActivityLog.id.desc()).paginate(
        page=page, per_page=25, error_out=False
    )
    return render_template("settings/activity.html", pagination=pagination)
