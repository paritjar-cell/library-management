from flask import (
    Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import or_

from ..constants import MEMBER_TYPES, ROLE_MEMBER
from ..extensions import db
from ..forms import MemberForm, clean_str
from ..models import Borrowing, BorrowingDetail, Fine, Member, Reservation, User
from ..services.circulation import (
    active_loan_count, member_limits, outstanding_fines, overdue_loan_count,
)
from ..services.notifications import flash_success
from ..utils.decorators import staff_required
from ..utils.helpers import like_pattern, log_activity

bp = Blueprint("members", __name__, url_prefix="/members")


@bp.route("/")
@staff_required
def index():
    q = request.args.get("q", "").strip()
    member_type = request.args.get("type", "")
    status = request.args.get("status", "")
    page = request.args.get("page", 1, type=int)
    query = Member.query
    if q:
        like = like_pattern(q)
        query = query.filter(or_(
            Member.member_code.ilike(like, escape="\\"), Member.first_name.ilike(like, escape="\\"),
            Member.last_name.ilike(like, escape="\\"), Member.email.ilike(like, escape="\\"),
            Member.phone.ilike(like, escape="\\"),
        ))
    if member_type:
        query = query.filter(Member.member_type == member_type)
    if status:
        query = query.filter(Member.status == status)
    pagination = query.order_by(Member.member_code).paginate(
        page=page, per_page=current_app.config["ITEMS_PER_PAGE"], error_out=False
    )
    return render_template(
        "members/list.html", pagination=pagination, q=q, member_type=member_type,
        status=status, member_types=MEMBER_TYPES,
    )


@bp.route("/new", methods=["GET", "POST"])
@staff_required
def create():
    form = MemberForm()
    if request.method == "GET":
        from ..utils.helpers import today
        form.joined_at.data = today()
    if form.validate_on_submit():
        member = Member()
        _fill_member(form, member)
        db.session.add(member)
        db.session.flush()
        if form.create_account.data:
            user = User(
                username=member.member_code, full_name=member.full_name, email=member.email,
                role=ROLE_MEMBER, member_id=member.id, is_enabled=True,
                must_change_password=True,
            )
            user.set_password(form.account_password.data)
            db.session.add(user)
        log_activity("create_member", f"เพิ่มสมาชิก: {member.member_code}")
        db.session.commit()
        flash_success(f"เพิ่มสมาชิก {member.full_name} เรียบร้อยแล้ว")
        return redirect(url_for("members.detail", member_id=member.id))
    return render_template("members/form.html", form=form, member=None)


def _fill_member(form, member):
    member.member_code = form.member_code.data.strip()
    member.first_name = form.first_name.data.strip()
    member.last_name = form.last_name.data.strip()
    member.member_type = form.member_type.data
    member.email = clean_str(form.email.data)
    member.phone = clean_str(form.phone.data)
    member.department = clean_str(form.department.data)
    member.address = clean_str(form.address.data)
    member.joined_at = form.joined_at.data
    member.status = form.status.data
    member.notes = clean_str(form.notes.data)


@bp.route("/me")
@login_required
def me():
    if not current_user.member_id:
        flash("บัญชีนี้ไม่ได้เชื่อมกับข้อมูลสมาชิก", "warning")
        return redirect(url_for("dashboard.index"))
    return redirect(url_for("members.detail", member_id=current_user.member_id))


@bp.route("/<int:member_id>")
@login_required
def detail(member_id):
    member = db.get_or_404(Member, member_id)
    # สมาชิกดูได้เฉพาะข้อมูลของตนเอง
    if not current_user.is_staff and current_user.member_id != member.id:
        abort(403)
    history = (
        BorrowingDetail.query.join(Borrowing, BorrowingDetail.borrowing_id == Borrowing.id)
        .filter(Borrowing.member_id == member.id)
        .order_by(Borrowing.borrowed_at.desc(), BorrowingDetail.id.desc()).limit(50).all()
    )
    fines = Fine.query.filter_by(member_id=member.id).order_by(Fine.created_at.desc()).all()
    reservations = (
        Reservation.query.filter_by(member_id=member.id)
        .order_by(Reservation.created_at.desc()).limit(20).all()
    )
    max_books, loan_days = member_limits(member)
    return render_template(
        "members/detail.html", member=member, history=history, fines=fines,
        reservations=reservations, max_books=max_books, loan_days=loan_days,
        active_count=active_loan_count(member), overdue_count=overdue_loan_count(member),
        owed=outstanding_fines(member),
    )


@bp.route("/<int:member_id>/edit", methods=["GET", "POST"])
@staff_required
def edit(member_id):
    member = db.get_or_404(Member, member_id)
    form = MemberForm(obj=member, member=member)
    if form.validate_on_submit():
        _fill_member(form, member)
        if member.user:
            member.user.full_name = member.full_name
        log_activity("update_member", f"แก้ไขสมาชิก: {member.member_code}")
        db.session.commit()
        flash_success(f"บันทึกข้อมูล {member.full_name} เรียบร้อยแล้ว")
        return redirect(url_for("members.detail", member_id=member.id))
    return render_template("members/form.html", form=form, member=member)


@bp.route("/<int:member_id>/status", methods=["POST"])
@staff_required
def toggle_status(member_id):
    member = db.get_or_404(Member, member_id)
    member.status = "active" if member.status == "suspended" else "suspended"
    label = "ระงับ" if member.status == "suspended" else "เปิดใช้งาน"
    log_activity("member_status", f"{label}สมาชิก: {member.member_code}")
    db.session.commit()
    flash_success(f"{label}สมาชิก {member.full_name} เรียบร้อยแล้ว")
    return redirect(url_for("members.detail", member_id=member.id))


@bp.route("/<int:member_id>/delete", methods=["POST"])
@staff_required
def delete(member_id):
    member = db.get_or_404(Member, member_id)
    if member.borrowings or member.fines:
        flash("ไม่สามารถลบสมาชิกที่มีประวัติการยืมหรือค่าปรับได้ ให้ใช้การระงับสมาชิกแทน", "danger")
        return redirect(url_for("members.detail", member_id=member.id))
    name = member.full_name
    if member.user:
        db.session.delete(member.user)
    db.session.delete(member)
    log_activity("delete_member", f"ลบสมาชิก: {name}")
    db.session.commit()
    flash_success(f"ลบสมาชิก {name} เรียบร้อยแล้ว")
    return redirect(url_for("members.index"))


@bp.route("/search")
@staff_required
def search():
    """ค้นหาสมาชิกแบบ JSON พร้อมสถานะการยืม (ใช้ในหน้าบันทึกการยืม)"""
    q = request.args.get("q", "").strip()
    if len(q) < 1:
        return jsonify([])
    like = like_pattern(q)
    members = Member.query.filter(or_(
        Member.member_code.ilike(like, escape="\\"), Member.first_name.ilike(like, escape="\\"),
        Member.last_name.ilike(like, escape="\\"),
    )).order_by(Member.member_code).limit(8).all()
    result = []
    for m in members:
        max_books, _ = member_limits(m)
        result.append({
            "code": m.member_code, "name": m.full_name, "status": m.status,
            "type": m.member_type, "active": active_loan_count(m), "max": max_books,
            "owed": float(outstanding_fines(m)), "overdue": overdue_loan_count(m),
        })
    return jsonify(result)
