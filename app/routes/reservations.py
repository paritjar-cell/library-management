from flask import (
    Blueprint, abort, current_app, flash, redirect, render_template, request, url_for,
)
from flask_login import current_user, login_required

from ..extensions import db
from ..models import Book, Member, Reservation
from ..services.notifications import flash_success
from ..services.reservations import (
    ReservationError, cancel_reservation, create_reservation, expire_reservations,
)
from ..utils.helpers import log_activity, safe_next_url

bp = Blueprint("reservations", __name__, url_prefix="/reservations")


@bp.route("/")
@login_required
def index():
    expire_reservations()
    status = request.args.get("status", "")
    page = request.args.get("page", 1, type=int)
    query = Reservation.query
    if not current_user.is_staff:
        query = query.filter(Reservation.member_id == (current_user.member_id or 0))
    if status == "active":
        query = query.filter(Reservation.status.in_(("waiting", "ready")))
    elif status in ("waiting", "ready", "fulfilled", "cancelled", "expired"):
        query = query.filter(Reservation.status == status)
    pagination = query.order_by(Reservation.created_at.desc(), Reservation.id.desc()).paginate(
        page=page, per_page=current_app.config["ITEMS_PER_PAGE"], error_out=False
    )
    return render_template("reservations/list.html", pagination=pagination, status=status)


@bp.route("/create", methods=["POST"])
@login_required
def create():
    book = db.get_or_404(Book, request.form.get("book_id", type=int) or 0)
    back = safe_next_url(request.form.get("next")) or url_for("books.detail", book_id=book.id)
    if current_user.is_staff:
        code = request.form.get("member_code", "").strip()
        member = Member.query.filter(db.func.lower(Member.member_code) == code.lower()).first() if code else None
        if member is None:
            flash("กรุณาระบุรหัสสมาชิกที่ถูกต้องเพื่อจองหนังสือ", "danger")
            return redirect(back)
    else:
        member = current_user.member
        if member is None:
            flash("บัญชีนี้ไม่ได้เชื่อมกับข้อมูลสมาชิก จึงไม่สามารถจองหนังสือได้", "danger")
            return redirect(back)
    try:
        create_reservation(member, book)
    except ReservationError as exc:
        flash(str(exc), "danger")
    else:
        log_activity("reserve", f"{member.member_code} จอง {book.title}")
        db.session.commit()
        flash_success(f"จอง “{book.title}” เรียบร้อยแล้ว", url_for("reservations.index"))
    return redirect(back)


@bp.route("/<int:reservation_id>/cancel", methods=["POST"])
@login_required
def cancel(reservation_id):
    reservation = db.get_or_404(Reservation, reservation_id)
    # สมาชิกยกเลิกได้เฉพาะการจองของตนเอง
    if not current_user.is_staff and reservation.member_id != current_user.member_id:
        abort(403)
    try:
        cancel_reservation(reservation)
    except ReservationError as exc:
        flash(str(exc), "danger")
    else:
        log_activity("cancel_reservation", f"ยกเลิกการจอง #{reservation.id}")
        db.session.commit()
        flash_success("ยกเลิกการจองเรียบร้อยแล้ว")
    return redirect(safe_next_url(request.form.get("next")) or url_for("reservations.index"))
