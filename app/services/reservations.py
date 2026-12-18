"""ตรรกะการจองหนังสือและการจัดคิว"""
from datetime import timedelta

from sqlalchemy.exc import IntegrityError

from ..extensions import db
from ..models import BookCopy, BorrowingDetail, Reservation, SystemSetting
from ..utils.helpers import safe_url, today
from .notifications import notify_member


class ReservationError(Exception):
    """ข้อผิดพลาดเชิงธุรกิจของระบบจอง (ข้อความภาษาไทยแสดงให้ผู้ใช้ได้)"""


def assign_reservation(reservation, copy):
    """กันเล่มที่ว่างให้ผู้จองคนแรกในคิว และแจ้งเตือน"""
    hold_days = SystemSetting.get_int("reservation_hold_days", 3)
    copy.status = "reserved"
    reservation.status = "ready"
    reservation.copy_id = copy.id
    reservation.hold_until = today() + timedelta(days=hold_days)
    notify_member(
        reservation.member, "reservation_ready", "หนังสือที่จองพร้อมให้รับแล้ว",
        f"“{copy.book.title}” พร้อมให้รับภายในวันที่ "
        f"{reservation.hold_until:%d/%m/}{reservation.hold_until.year + 543}",
        safe_url("reservations.index"),
        dedupe_key=f"reservation-ready:{reservation.id}",
    )


def release_copy(copy):
    """เล่มหนังสือว่างลง: ถ้ามีคิวจองให้กันไว้ให้คนแรก ไม่เช่นนั้นตั้งเป็น available"""
    nxt = (
        Reservation.query.filter_by(book_id=copy.book_id, status="waiting")
        .order_by(Reservation.created_at, Reservation.id)
        .first()
    )
    if nxt is not None:
        assign_reservation(nxt, copy)
    else:
        copy.status = "available"


def create_reservation(member, book):
    if member.status != "active":
        raise ReservationError("บัญชีสมาชิกถูกระงับ ไม่สามารถจองหนังสือได้")
    copies = book.copies
    if not copies or all(c.status == "lost" for c in copies):
        raise ReservationError("หนังสือเรื่องนี้ไม่มีเล่มที่ให้บริการ")
    if any(c.status == "available" for c in copies):
        raise ReservationError("ยังมีเล่มว่างอยู่ สามารถยืมได้โดยไม่ต้องจอง")
    already = (
        BorrowingDetail.query.join(BookCopy, BorrowingDetail.copy_id == BookCopy.id)
        .filter(BookCopy.book_id == book.id, BorrowingDetail.status == "borrowed")
        .join(BorrowingDetail.borrowing)
        .filter_by(member_id=member.id)
        .count()
    )
    if already:
        raise ReservationError("คุณกำลังยืมหนังสือเรื่องนี้อยู่")
    active = Reservation.query.filter(
        Reservation.member_id == member.id, Reservation.book_id == book.id,
        Reservation.status.in_(("waiting", "ready")),
    ).first()
    if active:
        raise ReservationError("คุณจองหนังสือเรื่องนี้ไว้แล้ว")
    reservation = Reservation(book_id=book.id, member_id=member.id, status="waiting")
    db.session.add(reservation)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        raise ReservationError("คุณจองหนังสือเรื่องนี้ไว้แล้ว")
    return reservation


def cancel_reservation(reservation):
    if not reservation.is_active:
        raise ReservationError("รายการจองนี้ไม่สามารถยกเลิกได้")
    was_ready = reservation.status == "ready"
    copy = reservation.copy
    reservation.status = "cancelled"
    reservation.copy_id = None
    reservation.hold_until = None
    db.session.flush()
    if was_ready and copy is not None and copy.status == "reserved":
        release_copy(copy)  # ส่งต่อเล่มให้คิวถัดไป
    db.session.commit()


def expire_reservations(commit=True):
    """ยกเลิกการจองที่เลยกำหนดรับหนังสือ แล้วส่งเล่มต่อให้คิวถัดไป"""
    overdue = Reservation.query.filter(
        Reservation.status == "ready", Reservation.hold_until < today()
    ).all()
    for reservation in overdue:
        copy = reservation.copy
        reservation.status = "expired"
        reservation.copy_id = None
        db.session.flush()
        if copy is not None and copy.status == "reserved":
            release_copy(copy)
        notify_member(
            reservation.member, "info", "การจองหมดเวลารับ",
            f"การจอง “{reservation.book.title}” หมดเวลารับหนังสือแล้ว",
            dedupe_key=f"reservation-expired:{reservation.id}",
        )
    if overdue and commit:
        db.session.commit()
    return len(overdue)
