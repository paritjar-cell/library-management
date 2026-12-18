from datetime import date

from flask import (
    Blueprint, abort, current_app, flash, redirect, render_template, request, url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import func, or_

from ..extensions import db
from ..models import BookCopy, Borrowing, BorrowingDetail, Member
from ..services.circulation import (
    CirculationError, borrow_books, cancel_borrowing, member_limits, return_all,
    return_detail,
)
from ..services.notifications import flash_success, notify_member
from ..services.reservations import expire_reservations
from ..utils.decorators import staff_required
from ..utils.helpers import like_pattern, log_activity, today

bp = Blueprint("borrowing", __name__, url_prefix="/borrowing")


@bp.route("/")
@staff_required
def index():
    q = request.args.get("q", "").strip()
    status = request.args.get("status", "")
    page = request.args.get("page", 1, type=int)
    query = Borrowing.query.join(Member, Borrowing.member_id == Member.id)
    if q:
        like = like_pattern(q)
        query = query.filter(or_(
            Borrowing.borrow_no.ilike(like, escape="\\"), Member.member_code.ilike(like, escape="\\"),
            Member.first_name.ilike(like, escape="\\"), Member.last_name.ilike(like, escape="\\"),
            Borrowing.details.any(BorrowingDetail.copy.has(BookCopy.copy_code.ilike(like, escape="\\"))),
        ))
    if status == "overdue":
        query = query.filter(
            Borrowing.status == "active", Borrowing.due_date < today(),
            Borrowing.details.any(BorrowingDetail.status == "borrowed"),
        )
    elif status in ("active", "returned", "cancelled"):
        query = query.filter(Borrowing.status == status)
    pagination = query.order_by(Borrowing.borrowed_at.desc(), Borrowing.id.desc()).paginate(
        page=page, per_page=current_app.config["ITEMS_PER_PAGE"], error_out=False
    )
    return render_template("borrowing/list.html", pagination=pagination, q=q, status=status)


@bp.route("/new", methods=["GET", "POST"])
@staff_required
def new():
    expire_reservations()
    posted = {
        "member_code": request.values.get("member_code", "").strip(),
        "copy_codes": [c for c in request.values.getlist("copy_code") if c.strip()] or [""],
        "due_date": request.form.get("due_date", ""),
        "notes": request.form.get("notes", "").strip(),
    }
    if request.method == "POST":
        member = Member.query.filter(
            func.lower(Member.member_code) == posted["member_code"].lower()
        ).first() if posted["member_code"] else None
        try:
            if member is None:
                raise CirculationError("ไม่พบสมาชิกตามรหัสที่ระบุ")
            due = None
            if posted["due_date"]:
                try:
                    due = date.fromisoformat(posted["due_date"])
                except ValueError:
                    raise CirculationError("รูปแบบวันกำหนดคืนไม่ถูกต้อง")
            borrowing = borrow_books(
                member, request.form.getlist("copy_code"), current_user, due, posted["notes"]
            )
        except CirculationError as exc:
            flash(str(exc), "danger")
            return render_template("borrowing/new.html", posted=posted), 400
        link = url_for("borrowing.detail", borrowing_id=borrowing.id)
        log_activity("borrow", f"{borrowing.borrow_no} สมาชิก {member.member_code} "
                               f"จำนวน {len(borrowing.details)} เล่ม")
        notify_member(
            member, "info", "บันทึกการยืมหนังสือ",
            f"ยืมหนังสือ {len(borrowing.details)} เล่ม กำหนดคืน "
            f"{borrowing.due_date:%d/%m/}{borrowing.due_date.year + 543}", link,
            dedupe_key=f"borrow:{borrowing.id}",
        )
        db.session.commit()
        flash_success(f"บันทึกการยืม {borrowing.borrow_no} เรียบร้อยแล้ว", link)
        return redirect(link)
    return render_template("borrowing/new.html", posted=posted)


@bp.route("/<int:borrowing_id>")
@login_required
def detail(borrowing_id):
    borrowing = db.get_or_404(Borrowing, borrowing_id)
    if not current_user.is_staff and current_user.member_id != borrowing.member_id:
        abort(403)  # สมาชิกดูได้เฉพาะรายการของตนเอง
    return render_template("borrowing/detail.html", borrowing=borrowing)


@bp.route("/items/<int:detail_id>/return", methods=["POST"])
@staff_required
def return_item(detail_id):
    detail = db.get_or_404(BorrowingDetail, detail_id)
    lost = request.form.get("lost") == "1"
    try:
        fine = return_detail(detail, current_user, lost=lost)
    except CirculationError as exc:
        flash(str(exc), "danger")
    else:
        title = detail.copy.book.title
        log_activity("return_lost" if lost else "return", f"{detail.borrowing.borrow_no} {detail.copy.copy_code}")
        if fine:
            notify_member(
                detail.borrowing.member, "info", "มีค่าปรับ",
                f"ค่าปรับจาก “{title}” จำนวน {fine.amount:,.2f} บาท",
                url_for("members.detail", member_id=detail.borrowing.member_id),
            )
        db.session.commit()
        msg = f"บันทึกหนังสือสูญหาย “{title}” แล้ว" if lost else f"รับคืน “{title}” เรียบร้อยแล้ว"
        if fine:
            msg += f" (ค่าปรับ {fine.amount:,.2f} บาท)"
        flash_success(msg)
    return redirect(url_for("borrowing.detail", borrowing_id=detail.borrowing_id))


@bp.route("/<int:borrowing_id>/return-all", methods=["POST"])
@staff_required
def return_everything(borrowing_id):
    borrowing = db.get_or_404(Borrowing, borrowing_id)
    try:
        fines = return_all(borrowing, current_user)
    except CirculationError as exc:
        flash(str(exc), "danger")
    else:
        log_activity("return_all", borrowing.borrow_no)
        db.session.commit()
        msg = f"รับคืนหนังสือทั้งหมดของรายการ {borrowing.borrow_no} เรียบร้อยแล้ว"
        if fines:
            msg += f" (ค่าปรับรวม {sum(f.amount for f in fines):,.2f} บาท)"
        flash_success(msg)
    return redirect(url_for("borrowing.detail", borrowing_id=borrowing.id))


@bp.route("/<int:borrowing_id>/cancel", methods=["POST"])
@staff_required
def cancel(borrowing_id):
    borrowing = db.get_or_404(Borrowing, borrowing_id)
    try:
        cancel_borrowing(borrowing)
    except CirculationError as exc:
        flash(str(exc), "danger")
    else:
        log_activity("cancel_borrowing", borrowing.borrow_no)
        db.session.commit()
        flash_success(f"ยกเลิกรายการ {borrowing.borrow_no} เรียบร้อยแล้ว")
    return redirect(url_for("borrowing.detail", borrowing_id=borrowing.id))
