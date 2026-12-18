"""สร้างและจัดการการแจ้งเตือน"""
from datetime import timedelta

from flask import flash
from flask_login import current_user
from sqlalchemy.exc import IntegrityError

from ..constants import STAFF_ROLES
from ..extensions import db
from ..models import Borrowing, BorrowingDetail, Notification, SystemSetting, User
from ..utils.helpers import safe_url, today


def notify(user, kind, title, message, link=None, dedupe_key=None):
    """เพิ่มแจ้งเตือนให้ผู้ใช้ (ไม่ commit — ผู้เรียกเป็นคน commit)"""
    if user is None:
        return None
    if dedupe_key:
        exists = Notification.query.filter_by(user_id=user.id, dedupe_key=dedupe_key).first()
        if exists:
            return None
    item = Notification(
        user_id=user.id, kind=kind, title=title, message=message,
        link=link, dedupe_key=dedupe_key,
    )
    db.session.add(item)
    return item


def notify_member(member, kind, title, message, link=None, dedupe_key=None):
    """แจ้งเตือนสมาชิก (เฉพาะสมาชิกที่มีบัญชีผู้ใช้)"""
    if member is not None and member.user is not None:
        return notify(member.user, kind, title, message, link, dedupe_key)
    return None


def flash_success(message, link=None):
    """แสดง Toast และบันทึกแจ้งเตือน 'ทำรายการสำเร็จ' ให้ผู้ใช้ที่ทำรายการ"""
    flash(message, "success")
    if current_user.is_authenticated:
        notify(current_user._get_current_object(), "success", "ทำรายการสำเร็จ", message, link)
        db.session.commit()


def refresh_due_notifications():
    """ตรวจรายการใกล้ครบกำหนด/เกินกำหนด แล้วสร้างแจ้งเตือน (ไม่ซ้ำด้วย dedupe_key)"""
    soon_days = SystemSetting.get_int("due_soon_days", 2)
    limit = today() + timedelta(days=soon_days)
    rows = (
        db.session.query(BorrowingDetail, Borrowing)
        .join(Borrowing, BorrowingDetail.borrowing_id == Borrowing.id)
        .filter(BorrowingDetail.status == "borrowed", Borrowing.due_date <= limit)
        .all()
    )
    overdue_total = 0
    for detail, borrowing in rows:
        title = detail.copy.book.title
        link = safe_url("borrowing.detail", borrowing_id=borrowing.id)
        if borrowing.due_date < today():
            overdue_total += 1
            days = (today() - borrowing.due_date).days
            notify_member(
                borrowing.member, "overdue", "หนังสือเกินกำหนดคืน",
                f"“{title}” เกินกำหนดคืนมา {days} วัน", link,
                dedupe_key=f"overdue:{detail.id}:{today().isoformat()}",
            )
        else:
            notify_member(
                borrowing.member, "due_soon", "ใกล้ถึงวันคืน",
                f"“{title}” ครบกำหนดคืนวันที่ {borrowing.due_date:%d/%m/}{borrowing.due_date.year + 543}",
                link, dedupe_key=f"due:{detail.id}",
            )
    if overdue_total:
        staff = User.query.filter(User.role.in_(STAFF_ROLES), User.is_enabled.is_(True)).all()
        for user in staff:
            notify(
                user, "overdue", "สรุปรายการเกินกำหนด",
                f"วันนี้มีหนังสือเกินกำหนดคืน {overdue_total} รายการ",
                safe_url("reports.view", name="overdue"),
                dedupe_key=f"overdue-summary:{today().isoformat()}",
            )
    try:
        db.session.commit()
    except IntegrityError:  # มี Request อื่นสร้างแจ้งเตือนเดียวกันไปแล้ว
        db.session.rollback()
