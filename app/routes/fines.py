from decimal import Decimal, InvalidOperation

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import func, or_

from ..extensions import db
from ..models import Fine, Member, Payment
from ..services.notifications import flash_success, notify_member
from ..utils.decorators import admin_required, staff_required
from ..utils.helpers import like_pattern, log_activity, now, safe_next_url, today

bp = Blueprint("fines", __name__, url_prefix="/fines")


@bp.route("/")
@staff_required
def index():
    q = request.args.get("q", "").strip()
    status = request.args.get("status", "")
    page = request.args.get("page", 1, type=int)
    query = Fine.query.join(Member, Fine.member_id == Member.id)
    if q:
        like = like_pattern(q)
        query = query.filter(or_(
            Member.member_code.ilike(like, escape="\\"), Member.first_name.ilike(like, escape="\\"),
            Member.last_name.ilike(like, escape="\\"),
        ))
    if status == "outstanding":
        query = query.filter(Fine.status.in_(("unpaid", "partial")))
    elif status in ("unpaid", "partial", "paid", "waived"):
        query = query.filter(Fine.status == status)
    pagination = query.order_by(Fine.created_at.desc(), Fine.id.desc()).paginate(
        page=page, per_page=current_app.config["ITEMS_PER_PAGE"], error_out=False
    )
    open_fines = Fine.query.filter(Fine.status.in_(("unpaid", "partial"))).all()
    outstanding = sum((f.balance for f in open_fines), Decimal("0.00"))
    month_start = today().replace(day=1)
    collected = db.session.query(func.sum(Payment.amount)).filter(Payment.paid_at >= month_start).scalar() or Decimal("0.00")
    return render_template(
        "fines/list.html", pagination=pagination, q=q, status=status,
        outstanding=outstanding, collected=collected, open_count=len(open_fines),
    )


@bp.route("/<int:fine_id>/pay", methods=["POST"])
@staff_required
def pay(fine_id):
    fine = db.get_or_404(Fine, fine_id)
    back = safe_next_url(request.form.get("next")) or url_for("fines.index")
    try:
        amount = Decimal(request.form.get("amount", "").strip()).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        flash("จำนวนเงินไม่ถูกต้อง", "danger")
        return redirect(back)
    method = request.form.get("method", "cash")
    if method not in ("cash", "transfer", "other"):
        method = "cash"
    if fine.status in ("paid", "waived"):
        flash("รายการนี้ไม่มียอดค้างชำระ", "warning")
    elif amount <= 0 or amount > fine.balance:
        flash(f"จำนวนเงินต้องมากกว่า 0 และไม่เกินยอดค้าง {fine.balance:,.2f} บาท", "danger")
    else:
        fine.payments.append(Payment(
            amount=amount, method=method, received_by_id=current_user.id, paid_at=now(),
            note=(request.form.get("note", "").strip() or None),
        ))
        db.session.flush()
        fine.refresh_status()
        log_activity("pay_fine", f"ชำระค่าปรับ #{fine.id} {amount:,.2f} บาท")
        notify_member(fine.member, "info", "บันทึกการชำระค่าปรับ", f"ชำระค่าปรับ {amount:,.2f} บาท เรียบร้อย")
        db.session.commit()
        flash_success(f"บันทึกการชำระ {amount:,.2f} บาท เรียบร้อยแล้ว")
    return redirect(back)


@bp.route("/<int:fine_id>/waive", methods=["POST"])
@admin_required
def waive(fine_id):
    fine = db.get_or_404(Fine, fine_id)
    back = safe_next_url(request.form.get("next")) or url_for("fines.index")
    if fine.status in ("paid", "waived"):
        flash("รายการนี้ไม่มียอดค้างชำระ", "warning")
    else:
        fine.status = "waived"
        fine.note = (request.form.get("note", "").strip() or "ผู้ดูแลระบบยกเว้นค่าปรับ")[:255]
        log_activity("waive_fine", f"ยกเว้นค่าปรับ #{fine.id}")
        db.session.commit()
        flash_success("ยกเว้นค่าปรับเรียบร้อยแล้ว")
    return redirect(back)
