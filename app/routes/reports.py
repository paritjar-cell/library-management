"""รายงาน: แสดงผลบนเว็บ พิมพ์ และส่งออก CSV / Excel"""
import csv
import io
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal

from flask import Blueprint, Response, abort, render_template, request
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy import func

from ..extensions import db
from ..models import (
    Book, BookCopy, Borrowing, BorrowingDetail, Category, Fine, Member, Payment,
    SystemSetting,
)
from ..constants import LABELS
from ..utils.decorators import staff_required
from ..utils.helpers import log_activity, thai_date, today

bp = Blueprint("reports", __name__, url_prefix="/reports")

REPORTS = {
    "books": ("รายงานหนังสือทั้งหมด", "รายชื่อหนังสือพร้อมจำนวนเล่มแยกตามสถานะ", ()),
    "popular": ("รายงานหนังสือยอดนิยม", "จัดอันดับหนังสือตามจำนวนครั้งที่ถูกยืม", ("range",)),
    "daily": ("รายงานการยืม-คืนรายวัน", "จำนวนการยืมและคืนในแต่ละวัน", ("range",)),
    "monthly": ("รายงานการยืม-คืนรายเดือน", "จำนวนการยืมและคืนในแต่ละเดือนของปีที่เลือก", ("year",)),
    "members": ("รายงานสมาชิก", "ข้อมูลสมาชิกพร้อมสถิติการยืมและยอดค้างชำระ", ()),
    "overdue": ("รายงานหนังสือเกินกำหนดคืน", "รายการที่ยังไม่คืนและเลยกำหนด พร้อมค่าปรับโดยประมาณ", ()),
    "fines": ("รายงานค่าปรับ", "รายการค่าปรับ การชำระ และยอดค้าง", ("range",)),
}


def parse_date(value, default):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return default


def build_books(_args):
    rows = []
    for b in Book.query.order_by(Book.title).all():
        rows.append([
            b.title, b.isbn or "-", b.author, b.category.name if b.category else "-",
            b.total_copies, b.count_status("available"), b.count_status("borrowed"),
            b.count_status("reserved"), b.count_status("maintenance"), b.count_status("lost"),
        ])
    return (["ชื่อหนังสือ", "ISBN", "ผู้แต่ง", "หมวดหมู่", "ทั้งหมด", "ว่าง", "ถูกยืม", "ถูกจอง", "ซ่อมบำรุง", "สูญหาย"], rows)


def build_popular(args):
    start, end = args["start"], args["end"]
    rows = (
        db.session.query(Book, func.count(BorrowingDetail.id))
        .join(BookCopy, BookCopy.book_id == Book.id)
        .join(BorrowingDetail, BorrowingDetail.copy_id == BookCopy.id)
        .join(Borrowing, BorrowingDetail.borrowing_id == Borrowing.id)
        .filter(
            BorrowingDetail.status != "cancelled",
            func.date(Borrowing.borrowed_at) >= start.isoformat(),
            func.date(Borrowing.borrowed_at) <= end.isoformat(),
        )
        .group_by(Book.id).order_by(func.count(BorrowingDetail.id).desc(), Book.title).limit(50).all()
    )
    data = [[i, b.title, b.author, b.category.name if b.category else "-", n] for i, (b, n) in enumerate(rows, 1)]
    return (["อันดับ", "ชื่อหนังสือ", "ผู้แต่ง", "หมวดหมู่", "จำนวนครั้งที่ยืม"], data)


def _daily_counts(start, end):
    borrowed = Counter()
    for ts, qty in (
        db.session.query(Borrowing.borrowed_at, func.count(BorrowingDetail.id))
        .join(BorrowingDetail, BorrowingDetail.borrowing_id == Borrowing.id)
        .filter(BorrowingDetail.status != "cancelled",
                func.date(Borrowing.borrowed_at) >= start.isoformat(),
                func.date(Borrowing.borrowed_at) <= end.isoformat())
        .group_by(Borrowing.id)
    ):
        borrowed[ts.date()] += qty
    returned = Counter()
    for (ts,) in db.session.query(BorrowingDetail.returned_at).filter(
        BorrowingDetail.status.in_(("returned", "lost")),
        func.date(BorrowingDetail.returned_at) >= start.isoformat(),
        func.date(BorrowingDetail.returned_at) <= end.isoformat(),
    ):
        returned[ts.date()] += 1
    return borrowed, returned


def build_daily(args):
    start, end = args["start"], args["end"]
    borrowed, returned = _daily_counts(start, end)
    rows, day = [], start
    while day <= end:
        rows.append([thai_date(day), borrowed[day], returned[day]])
        day += timedelta(days=1)
    rows.append(["รวม", sum(borrowed.values()), sum(returned.values())])
    return (["วันที่", "จำนวนที่ยืม (เล่ม)", "จำนวนที่คืน (เล่ม)"], rows)


def build_monthly(args):
    year = args["year"]
    borrowed, returned = _daily_counts(date(year, 1, 1), date(year, 12, 31))
    names = ["มกราคม", "กุมภาพันธ์", "มีนาคม", "เมษายน", "พฤษภาคม", "มิถุนายน",
             "กรกฎาคม", "สิงหาคม", "กันยายน", "ตุลาคม", "พฤศจิกายน", "ธันวาคม"]
    b, r = Counter(), Counter()
    for d, n in borrowed.items():
        b[d.month] += n
    for d, n in returned.items():
        r[d.month] += n
    rows = [[f"{names[m - 1]} {year + 543}", b[m], r[m]] for m in range(1, 13)]
    rows.append(["รวม", sum(b.values()), sum(r.values())])
    return (["เดือน", "จำนวนที่ยืม (เล่ม)", "จำนวนที่คืน (เล่ม)"], rows)


def build_members(_args):
    loans = dict(
        db.session.query(Borrowing.member_id, func.count(BorrowingDetail.id))
        .join(BorrowingDetail, BorrowingDetail.borrowing_id == Borrowing.id)
        .filter(BorrowingDetail.status != "cancelled").group_by(Borrowing.member_id).all()
    )
    active = dict(
        db.session.query(Borrowing.member_id, func.count(BorrowingDetail.id))
        .join(BorrowingDetail, BorrowingDetail.borrowing_id == Borrowing.id)
        .filter(BorrowingDetail.status == "borrowed").group_by(Borrowing.member_id).all()
    )
    owed = Counter()
    for f in Fine.query.filter(Fine.status.in_(("unpaid", "partial"))):
        owed[f.member_id] += f.balance
    rows = [
        [m.member_code, m.full_name, LABELS["member_type"][m.member_type][0], m.department or "-",
         LABELS["member_status"][m.status][0], thai_date(m.joined_at), loans.get(m.id, 0),
         active.get(m.id, 0), f"{owed[m.id]:,.2f}"]
        for m in Member.query.order_by(Member.member_code)
    ]
    return (["รหัสสมาชิก", "ชื่อ-นามสกุล", "ประเภท", "ห้อง/คณะ", "สถานะ", "วันที่สมัคร",
             "ยืมทั้งหมด (เล่ม)", "กำลังยืม (เล่ม)", "ค่าปรับค้าง (บาท)"], rows)


def build_overdue(_args):
    rate = SystemSetting.get_decimal("fine_per_day")
    details = (
        BorrowingDetail.query.join(Borrowing, BorrowingDetail.borrowing_id == Borrowing.id)
        .filter(BorrowingDetail.status == "borrowed", Borrowing.due_date < today())
        .order_by(Borrowing.due_date).all()
    )
    rows = [
        [d.borrowing.member.member_code, d.borrowing.member.full_name, d.copy.book.title,
         d.copy.copy_code, thai_date(d.due_date), d.days_overdue, f"{rate * d.days_overdue:,.2f}"]
        for d in details
    ]
    return (["รหัสสมาชิก", "ชื่อสมาชิก", "ชื่อหนังสือ", "รหัสเล่ม", "กำหนดคืน", "เกินกำหนด (วัน)", "ค่าปรับโดยประมาณ (บาท)"], rows)


def build_fines(args):
    start, end = args["start"], args["end"]
    fines = (
        Fine.query.filter(func.date(Fine.created_at) >= start.isoformat(),
                          func.date(Fine.created_at) <= end.isoformat())
        .order_by(Fine.created_at).all()
    )
    rows = []
    total = paid = Decimal("0.00")
    balance = Decimal("0.00")
    for f in fines:
        book = f.detail.copy.book.title if f.detail else "-"
        rows.append([
            thai_date(f.created_at), f.member.member_code, f.member.full_name, book,
            LABELS["fine_type"][f.fine_type][0], f.days_overdue, f"{f.amount:,.2f}",
            f"{f.paid_amount:,.2f}", f"{f.balance:,.2f}", LABELS["fine"][f.status][0],
        ])
        total += f.amount
        paid += f.paid_amount
        balance += f.balance
    rows.append(["รวม", "", "", "", "", "", f"{total:,.2f}", f"{paid:,.2f}", f"{balance:,.2f}", ""])
    return (["วันที่", "รหัสสมาชิก", "ชื่อสมาชิก", "หนังสือ", "ประเภท", "วันเกิน", "ค่าปรับ", "ชำระแล้ว", "ค้างชำระ", "สถานะ"], rows)


BUILDERS = {
    "books": build_books, "popular": build_popular, "daily": build_daily,
    "monthly": build_monthly, "members": build_members, "overdue": build_overdue,
    "fines": build_fines,
}


def to_csv(headers, rows, name):
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(headers)
    writer.writerows(rows)
    # BOM ทำให้ Excel อ่านภาษาไทยได้ถูกต้อง
    data = "\ufeff" + buffer.getvalue()
    return Response(
        data, mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={name}.csv"},
    )


def to_xlsx(title, headers, rows, name):
    wb = Workbook()
    ws = wb.active
    ws.title = title[:31]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="203B5C")
        cell.alignment = Alignment(horizontal="center")
    for row in rows:
        ws.append(row)
    for column in ws.columns:
        width = max(len(str(c.value)) if c.value is not None else 0 for c in column)
        ws.column_dimensions[column[0].column_letter].width = min(max(width + 4, 10), 50)
    out = io.BytesIO()
    wb.save(out)
    return Response(
        out.getvalue(),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={name}.xlsx"},
    )


@bp.route("/")
@staff_required
def index():
    return render_template("reports/index.html", reports=REPORTS)


@bp.route("/<name>")
@staff_required
def view(name):
    if name not in REPORTS:
        abort(404)
    title, description, filters = REPORTS[name]
    end = parse_date(request.args.get("end"), today())
    start = parse_date(request.args.get("start"), end - timedelta(days=29))
    if start > end:
        start, end = end, start
    if (end - start).days > 366:
        start = end - timedelta(days=366)
    year = request.args.get("year", today().year, type=int)
    if not 1900 <= year <= 2600:
        year = today().year
    args = {"start": start, "end": end, "year": year}
    headers, rows = BUILDERS[name](args)

    fmt = request.args.get("format")
    filename = f"report_{name}_{today().isoformat()}"
    if fmt in ("csv", "xlsx"):
        log_activity("export_report", f"{name} ({fmt})", commit=True)
        return to_csv(headers, rows, filename) if fmt == "csv" else to_xlsx(title, headers, rows, filename)
    return render_template(
        "reports/view.html", name=name, title=title, description=description,
        filters=filters, headers=headers, rows=rows, start=start, end=end, year=year,
        generated=today(),
    )
