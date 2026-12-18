"""ตรรกะการยืม-คืนหนังสือและค่าปรับ

จุดสำคัญด้าน Transaction: การเปลี่ยนสถานะเล่มหนังสือใช้ UPDATE ... WHERE status = '...'
แบบ Atomic และตรวจ rowcount ทำให้เล่มเดียวกันถูกยืมซ้ำไม่ได้ แม้มีคำขอพร้อมกัน
(มี Partial Unique Index ใน borrowing_details เป็นชั้นป้องกันที่สอง)
"""
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import func, update
from sqlalchemy.exc import IntegrityError

from ..extensions import db
from ..models import (
    BookCopy, Borrowing, BorrowingDetail, Fine, Reservation, SystemSetting,
)
from ..utils.helpers import now, today
from .reservations import expire_reservations, release_copy

MAX_ITEMS_PER_LOAN = 20


class CirculationError(Exception):
    """ข้อผิดพลาดเชิงธุรกิจของการยืม-คืน (ข้อความภาษาไทยแสดงให้ผู้ใช้ได้)"""


def member_limits(member):
    """คืนค่า (จำนวนเล่มสูงสุด, จำนวนวันที่ยืมได้) ตามประเภทสมาชิก"""
    kind = member.member_type
    return (
        SystemSetting.get_int(f"max_books_{kind}", 3),
        SystemSetting.get_int(f"loan_days_{kind}", 7),
    )


def active_loan_count(member):
    return (
        db.session.query(func.count(BorrowingDetail.id))
        .join(Borrowing, BorrowingDetail.borrowing_id == Borrowing.id)
        .filter(Borrowing.member_id == member.id, BorrowingDetail.status == "borrowed")
        .scalar()
    ) or 0


def overdue_loan_count(member):
    return (
        db.session.query(func.count(BorrowingDetail.id))
        .join(Borrowing, BorrowingDetail.borrowing_id == Borrowing.id)
        .filter(
            Borrowing.member_id == member.id, BorrowingDetail.status == "borrowed",
            Borrowing.due_date < today(),
        )
        .scalar()
    ) or 0


def outstanding_fines(member):
    fines = Fine.query.filter(
        Fine.member_id == member.id, Fine.status.in_(("unpaid", "partial"))
    ).all()
    return sum((f.balance for f in fines), Decimal("0.00"))


def calc_fine(due_date, returned_date):
    """คืน (จำนวนวันเกินกำหนด, ค่าปรับ) ตามอัตราต่อวันในหน้าตั้งค่า"""
    days = max((returned_date - due_date).days, 0)
    return days, SystemSetting.get_decimal("fine_per_day") * days


def check_member_can_borrow(member, additional):
    if member.status != "active":
        raise CirculationError("สมาชิกถูกระงับ ไม่สามารถยืมหนังสือได้")
    if SystemSetting.get_bool("block_on_unpaid_fines"):
        owed = outstanding_fines(member)
        if owed > 0:
            raise CirculationError(f"สมาชิกมีค่าปรับค้างชำระ {owed:,.2f} บาท กรุณาชำระก่อนยืม")
    overdue = overdue_loan_count(member)
    if overdue:
        raise CirculationError(f"สมาชิกมีหนังสือเกินกำหนดคืน {overdue} เล่ม กรุณาคืนก่อนยืมเพิ่ม")
    max_books, _ = member_limits(member)
    current = active_loan_count(member)
    if current + additional > max_books:
        raise CirculationError(
            f"ยืมได้สูงสุด {max_books} เล่ม (กำลังยืมอยู่ {current} เล่ม, ขอยืมเพิ่ม {additional} เล่ม)"
        )


def borrow_books(member, copy_codes, issued_by, due_date=None, notes=None):
    """บันทึกการยืมหลายเล่มในใบยืมเดียว (สำเร็จทั้งหมดหรือไม่สำเร็จเลย)"""
    codes = []
    for raw in copy_codes:
        code = (raw or "").strip().upper()
        if code and code not in codes:
            codes.append(code)
    if not codes:
        raise CirculationError("กรุณาระบุรหัสเล่มหนังสืออย่างน้อย 1 เล่ม")
    if len(codes) > MAX_ITEMS_PER_LOAN:
        raise CirculationError(f"ยืมได้ไม่เกิน {MAX_ITEMS_PER_LOAN} เล่มต่อรายการ")

    copies = BookCopy.query.filter(func.upper(BookCopy.copy_code).in_(codes)).all()
    found = {c.copy_code.upper(): c for c in copies}
    missing = [c for c in codes if c not in found]
    if missing:
        raise CirculationError("ไม่พบรหัสเล่ม: " + ", ".join(missing))

    expire_reservations(commit=False)
    check_member_can_borrow(member, len(codes))

    _, loan_days = member_limits(member)
    due = due_date or today() + timedelta(days=loan_days)
    if due < today() or due > today() + timedelta(days=365):
        raise CirculationError("วันกำหนดคืนต้องไม่ก่อนวันนี้และไม่เกิน 365 วัน")

    try:
        borrowing = Borrowing(
            borrow_no=uuid4().hex, member_id=member.id, issued_by_id=issued_by.id,
            borrowed_at=now(), due_date=due, status="active", notes=notes or None,
        )
        db.session.add(borrowing)
        for code in codes:
            copy = found[code]
            ready = Reservation.query.filter_by(
                copy_id=copy.id, member_id=member.id, status="ready"
            ).first()
            allowed = ("reserved",) if ready else ("available",)
            # UPDATE แบบมีเงื่อนไข: สำเร็จได้เพียงคำขอเดียวต่อเล่ม
            result = db.session.execute(
                update(BookCopy)
                .where(BookCopy.id == copy.id, BookCopy.status.in_(allowed))
                .values(status="borrowed", updated_at=now())
            )
            if result.rowcount != 1:
                raise CirculationError(
                    f"เล่ม {copy.copy_code} ไม่พร้อมให้ยืม "
                    f"({_copy_status_hint(copy)})"
                )
            if ready:
                ready.status = "fulfilled"
            borrowing.details.append(BorrowingDetail(copy_id=copy.id, status="borrowed"))
        db.session.flush()
        borrowing.borrow_no = f"BR{borrowing.borrowed_at:%Y%m%d}-{borrowing.id:05d}"
        db.session.commit()
        return borrowing
    except CirculationError:
        db.session.rollback()
        raise
    except IntegrityError:
        db.session.rollback()
        raise CirculationError("ทำรายการไม่สำเร็จ เล่มหนังสืออาจถูกยืมไปแล้ว กรุณาลองใหม่")


def _copy_status_hint(copy):
    db.session.refresh(copy)
    return {
        "borrowed": "ถูกยืมอยู่",
        "reserved": "ถูกจองโดยผู้อื่น",
        "maintenance": "อยู่ระหว่างซ่อมบำรุง",
        "lost": "สูญหาย",
    }.get(copy.status, "ไม่ว่าง")


def _return_one(detail, received_by, lost):
    """คืน 1 รายการ (ยังไม่ commit) คืนค่า Fine หรือ None"""
    ts = now()
    result = db.session.execute(
        update(BorrowingDetail)
        .where(BorrowingDetail.id == detail.id, BorrowingDetail.status == "borrowed")
        .values(
            status="lost" if lost else "returned", returned_at=ts,
            received_by_id=received_by.id, updated_at=ts,
        )
    )
    if result.rowcount != 1:
        raise CirculationError("รายการนี้ถูกคืนหรือยกเลิกไปแล้ว")
    db.session.refresh(detail)
    borrowing, copy = detail.borrowing, detail.copy

    days, amount = calc_fine(borrowing.due_date, ts.date())
    if lost:
        copy.status = "lost"
        amount += copy.book.price or Decimal("0.00")
    else:
        release_copy(copy)

    fine = None
    if amount > 0:
        fine = Fine(
            member_id=borrowing.member_id, detail_id=detail.id,
            fine_type="lost" if lost else "overdue", days_overdue=days,
            amount=amount, status="unpaid",
        )
        db.session.add(fine)

    db.session.flush()
    remaining = BorrowingDetail.query.filter_by(
        borrowing_id=borrowing.id, status="borrowed"
    ).count()
    if remaining == 0:
        borrowing.status = "returned"
    return fine


def return_detail(detail, received_by, lost=False):
    try:
        fine = _return_one(detail, received_by, lost)
        db.session.commit()
        return fine
    except CirculationError:
        db.session.rollback()
        raise


def return_all(borrowing, received_by):
    """คืนทุกเล่มที่ยังค้างในใบยืม คืนค่ารายการค่าปรับที่เกิดขึ้น"""
    items = list(borrowing.open_items)
    if not items:
        raise CirculationError("ไม่มีรายการที่ต้องคืน")
    try:
        fines = [f for f in (_return_one(d, received_by, False) for d in items) if f]
        db.session.commit()
        return fines
    except CirculationError:
        db.session.rollback()
        raise


def cancel_borrowing(borrowing):
    """ยกเลิกใบยืม ทำได้เฉพาะวันเดียวกับที่ยืมและยังไม่มีการคืนเล่มใด"""
    if borrowing.status != "active":
        raise CirculationError("ยกเลิกได้เฉพาะรายการที่กำลังยืมอยู่")
    if borrowing.borrowed_at.date() != today():
        raise CirculationError("ยกเลิกได้เฉพาะรายการที่ทำในวันนี้")
    if any(d.status != "borrowed" for d in borrowing.details):
        raise CirculationError("มีการคืนหนังสือบางเล่มแล้ว ไม่สามารถยกเลิกได้")
    for detail in borrowing.details:
        detail.status = "cancelled"
        release_copy(detail.copy)
    borrowing.status = "cancelled"
    db.session.commit()
