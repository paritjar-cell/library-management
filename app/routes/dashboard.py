from collections import Counter
from datetime import timedelta

from flask import Blueprint, render_template
from flask_login import current_user, login_required
from sqlalchemy import func

from ..extensions import db
from ..models import (
    ActivityLog, Book, BookCopy, Borrowing, BorrowingDetail, Fine, Member,
    Reservation,
)
from ..services.circulation import active_loan_count, outstanding_fines
from ..services.notifications import refresh_due_notifications
from ..services.reservations import expire_reservations
from ..utils.helpers import today

bp = Blueprint("dashboard", __name__)


def month_buckets(months=12):
    """รายการเดือนย้อนหลัง (ปี, เดือน) เรียงจากเก่าไปใหม่"""
    current = today().replace(day=1)
    result = []
    for _ in range(months):
        result.append((current.year, current.month))
        current = (current - timedelta(days=1)).replace(day=1)
    return list(reversed(result))


THAI_MONTHS = ["ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.", "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค."]


def monthly_borrow_series(months=12):
    buckets = month_buckets(months)
    start = today().replace(year=buckets[0][0], month=buckets[0][1], day=1)
    rows = (
        db.session.query(Borrowing.borrowed_at, func.count(BorrowingDetail.id))
        .join(BorrowingDetail, BorrowingDetail.borrowing_id == Borrowing.id)
        .filter(Borrowing.borrowed_at >= start, BorrowingDetail.status != "cancelled")
        .group_by(Borrowing.id)
        .all()
    )
    counts = Counter()
    for borrowed_at, qty in rows:
        counts[(borrowed_at.year, borrowed_at.month)] += qty
    labels = [f"{THAI_MONTHS[m - 1]} {str(y + 543)[-2:]}" for y, m in buckets]
    return labels, [counts[b] for b in buckets]


def popular_books(limit=5):
    return (
        db.session.query(Book, func.count(BorrowingDetail.id).label("loans"))
        .join(BookCopy, BookCopy.book_id == Book.id)
        .join(BorrowingDetail, BorrowingDetail.copy_id == BookCopy.id)
        .filter(BorrowingDetail.status != "cancelled")
        .group_by(Book.id)
        .order_by(func.count(BorrowingDetail.id).desc(), Book.title)
        .limit(limit)
        .all()
    )


def staff_stats():
    day = today()
    count = lambda q: q.scalar() or 0  # noqa: E731
    return {
        "total_books": count(db.session.query(func.count(Book.id))),
        "total_copies": count(db.session.query(func.count(BookCopy.id))),
        "available": count(db.session.query(func.count(BookCopy.id)).filter(BookCopy.status == "available")),
        "borrowed": count(db.session.query(func.count(BorrowingDetail.id)).filter(BorrowingDetail.status == "borrowed")),
        "members": count(db.session.query(func.count(Member.id))),
        "borrowed_today": count(
            db.session.query(func.count(BorrowingDetail.id))
            .join(Borrowing, BorrowingDetail.borrowing_id == Borrowing.id)
            .filter(func.date(Borrowing.borrowed_at) == day.isoformat(), BorrowingDetail.status != "cancelled")
        ),
        "returned_today": count(
            db.session.query(func.count(BorrowingDetail.id))
            .filter(
                func.date(BorrowingDetail.returned_at) == day.isoformat(),
                BorrowingDetail.status.in_(("returned", "lost")),
            )
        ),
        "overdue": count(
            db.session.query(func.count(BorrowingDetail.id))
            .join(Borrowing, BorrowingDetail.borrowing_id == Borrowing.id)
            .filter(BorrowingDetail.status == "borrowed", Borrowing.due_date < day)
        ),
    }


@bp.route("/")
@login_required
def index():
    expire_reservations()
    refresh_due_notifications()

    if not current_user.is_staff:
        return member_dashboard()

    labels, series = monthly_borrow_series()
    top = popular_books()
    recent = (
        Borrowing.query.order_by(Borrowing.borrowed_at.desc(), Borrowing.id.desc()).limit(8).all()
    )
    activities = ActivityLog.query.order_by(ActivityLog.created_at.desc(), ActivityLog.id.desc()).limit(10).all()
    return render_template(
        "dashboard/index.html", stats=staff_stats(), chart_labels=labels, chart_data=series,
        popular=top, recent=recent, activities=activities,
    )


def member_dashboard():
    member = current_user.member
    context = {"member": member, "loans": [], "reservations": [], "owed": 0, "active_count": 0}
    if member is not None:
        context["loans"] = (
            BorrowingDetail.query.join(Borrowing, BorrowingDetail.borrowing_id == Borrowing.id)
            .filter(Borrowing.member_id == member.id, BorrowingDetail.status == "borrowed")
            .order_by(Borrowing.due_date).all()
        )
        context["reservations"] = Reservation.query.filter(
            Reservation.member_id == member.id, Reservation.status.in_(("waiting", "ready"))
        ).all()
        context["owed"] = outstanding_fines(member)
        context["active_count"] = active_loan_count(member)
    return render_template("dashboard/member.html", **context)
