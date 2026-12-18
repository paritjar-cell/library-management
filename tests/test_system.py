"""ทดสอบระบบ: เริ่มต้น, Login, สิทธิ์, หนังสือ, สมาชิก, ยืม-คืน, ค่าปรับ, จอง, ค้นหา, Dashboard"""
from datetime import timedelta

import pytest
from sqlalchemy import inspect

from app.extensions import db
from app.models import (
    Book, BookCopy, Borrowing, BorrowingDetail, Fine, Member, Notification, Reservation,
    SystemSetting, User,
)
from app.services import circulation
from app.services.circulation import CirculationError
from app.utils.helpers import today
from tests.conftest import login, make_user


# ---------- เริ่มต้นระบบและฐานข้อมูล ----------
def test_app_starts_and_login_page(client):
    assert client.get("/login").status_code == 200


def test_database_has_all_tables(app):
    names = set(inspect(db.engine).get_table_names())
    expected = {"users", "members", "books", "book_copies", "categories", "borrowings",
                "borrowing_details", "fines", "payments", "reservations", "notifications",
                "system_settings", "activity_logs"}
    assert expected <= names


def test_foreign_keys_enforced(app):
    db.session.add(BookCopy(book_id=9999, copy_code="X"))
    with pytest.raises(Exception):
        db.session.commit()
    db.session.rollback()


# ---------- Authentication ----------
def test_password_is_hashed(app, data):
    user = data["admin"]
    assert user.password_hash != "Passw0rd1"
    assert user.check_password("Passw0rd1") and not user.check_password("wrong")


def test_login_logout(client, data):
    r = login(client, "admin1")
    assert "แดชบอร์ด".encode() in r.data or b"Dashboard" in r.data
    r = client.post("/logout", follow_redirects=True)
    assert "เข้าสู่ระบบ".encode() in r.data
    assert client.get("/", follow_redirects=False).status_code == 302


def test_login_wrong_password_and_lockout(client, data):
    for _ in range(5):
        client.post("/login", data={"username": "admin1", "password": "bad"})
    user = User.query.filter_by(username="admin1").first()
    assert user.is_locked
    r = login(client, "admin1")  # รหัสถูกแต่ถูกล็อก
    assert "ถูกล็อก".encode() in r.data


def test_disabled_user_cannot_login(client, data):
    data["librarian"].is_enabled = False
    db.session.commit()
    r = login(client, "lib1")
    assert "ปิดใช้งาน".encode() in r.data


def test_open_redirect_blocked(client, data):
    r = client.post("/login?next=//evil.com", data={"username": "admin1", "password": "Passw0rd1"})
    assert "evil.com" not in r.headers["Location"]


def test_change_password(client, data):
    login(client, "S001")
    r = client.post("/change-password", data={
        "current_password": "Passw0rd1", "new_password": "NewPass123", "confirm_password": "NewPass123"})
    assert r.status_code == 302
    assert User.query.filter_by(username="S001").first().check_password("NewPass123")
    r = client.post("/change-password", data={
        "current_password": "NewPass123", "new_password": "short", "confirm_password": "short"})
    assert r.status_code == 200 and "8".encode() in r.data


def test_forced_password_change(client, data):
    make_user("newbie", "librarian", must_change_password=True)
    login(client, "newbie")
    assert client.get("/books/").status_code == 302
    assert "/change-password" in client.get("/books/").headers["Location"]


def test_default_admin_cli(app):
    from app.cli import create_admin_user
    user, password = create_admin_user()
    assert user.must_change_password and password and user.check_password(password)


# ---------- สิทธิ์ตาม Role ----------
@pytest.mark.parametrize("url", ["/settings/", "/settings/users", "/settings/activity"])
def test_admin_pages_forbidden_for_others(client, data, url):
    assert client.get(url).status_code == 302  # ยังไม่ล็อกอิน
    login(client, "lib1")
    assert client.get(url).status_code == 403
    client.post("/logout")
    login(client, "S001")
    assert client.get(url).status_code == 403
    client.post("/logout")
    login(client, "admin1")
    assert client.get(url).status_code == 200


@pytest.mark.parametrize("url", ["/members/", "/borrowing/", "/fines/", "/reports/", "/books/new", "/borrowing/new"])
def test_staff_pages_forbidden_for_member(client, data, url):
    login(client, "S001")
    assert client.get(url).status_code == 403
    client.post("/logout")
    login(client, "lib1")
    assert client.get(url).status_code == 200


def test_member_cannot_modify_via_url(client, data):
    login(client, "S001")
    book = data["book"]
    assert client.post(f"/books/{book.id}/delete").status_code == 403
    assert client.post(f"/books/{book.id}/edit", data={"title": "x"}).status_code == 403
    assert client.post(f"/members/{data['m2'].id}/status").status_code == 403


def test_member_cannot_see_others_data(client, data):
    borrowing = circulation.borrow_books(data["m2"], ["T-001"], data["librarian"])
    login(client, "S001")
    assert client.get(f"/members/{data['m2'].id}").status_code == 403
    assert client.get(f"/borrowing/{borrowing.id}").status_code == 403
    assert client.get(f"/members/{data['m1'].id}").status_code == 200


def test_member_cannot_cancel_others_reservation(client, data):
    circulation.borrow_books(data["m1"], ["T-001", "T-002"], data["librarian"])
    res = Reservation(book_id=data["book"].id, member_id=data["m2"].id)
    db.session.add(res)
    db.session.commit()
    login(client, "S001")
    assert client.post(f"/reservations/{res.id}/cancel").status_code == 403


def test_notification_privacy(client, data):
    note = Notification(user_id=data["student2"].id, title="t", message="m")
    db.session.add(note)
    db.session.commit()
    login(client, "S001")
    assert client.post(f"/notifications/{note.id}/read").status_code == 403


def test_csrf_enabled_in_production_config(app):
    from app import create_app
    prod = create_app("config.Config")
    assert prod.config["WTF_CSRF_ENABLED"] is True
    assert prod.config["SESSION_COOKIE_HTTPONLY"] is True


# ---------- หนังสือ ----------
def test_add_and_edit_book(client, data):
    login(client, "lib1")
    cat = data["book"].category_id
    r = client.post("/books/new", data={
        "title": "เคมีทั่วไป", "author": "ครูเคมี", "isbn": "978-0-306-40615-7", "category_id": cat,
        "price": "250", "initial_copies": 3}, follow_redirects=True)
    assert r.status_code == 200
    book = Book.query.filter_by(title="เคมีทั่วไป").first()
    assert book.isbn == "9780306406157" and book.total_copies == 3
    assert len({c.copy_code for c in book.copies}) == 3
    client.post(f"/books/{book.id}/edit", data={
        "title": "เคมีทั่วไป 2", "author": "ครูเคมี", "category_id": cat, "price": "300", "isbn": book.isbn})
    assert db.session.get(Book, book.id).title == "เคมีทั่วไป 2"


def test_duplicate_isbn_rejected(client, data):
    login(client, "lib1")
    r = client.post("/books/new", data={"title": "ซ้ำ", "author": "a", "isbn": "9781234567897", "initial_copies": 1})
    assert r.status_code == 200 and "ISBN นี้มีในระบบแล้ว".encode() in r.data


def test_cover_upload_validation(client, data):
    import io
    from PIL import Image
    login(client, "lib1")
    fake = {"title": "ปก", "author": "a", "initial_copies": 1, "cover": (io.BytesIO(b"not an image"), "x.png")}
    r = client.post("/books/new", data=fake, content_type="multipart/form-data")
    assert r.status_code == 200 and Book.query.filter_by(title="ปก").first() is None
    buf = io.BytesIO()
    Image.new("RGB", (20, 20), "red").save(buf, "PNG")
    buf.seek(0)
    r = client.post("/books/new", data={"title": "ปก", "author": "a", "initial_copies": 1,
                                        "cover": (buf, "ok.png")}, content_type="multipart/form-data")
    assert r.status_code == 302
    assert Book.query.filter_by(title="ปก").first().cover_image.endswith(".png")


def test_oversized_upload_rejected(client, data):
    import io
    login(client, "lib1")
    big = io.BytesIO(b"0" * (4 * 1024 * 1024))
    r = client.post("/books/new", data={"title": "big", "author": "a", "cover": (big, "a.png")},
                    content_type="multipart/form-data")
    assert r.status_code == 413


def test_search_and_pagination(client, data):
    login(client, "lib1")
    for i in range(25):
        book = Book(title=f"หนังสือ {i}", author="นักเขียน")
        db.session.add(book)
    db.session.commit()
    assert "ฟิสิกส์พื้นฐาน".encode() in client.get("/books/?q=ฟิสิกส์").data
    assert "ฟิสิกส์พื้นฐาน".encode() in client.get("/books/?q=9781234567897").data
    assert "ฟิสิกส์พื้นฐาน".encode() in client.get("/books/?q=สมชาย").data
    page2 = client.get("/books/?page=2")
    assert page2.status_code == 200
    assert client.get("/books/?q=%25").status_code == 200  # ตัวอักษรพิเศษของ LIKE


def test_cannot_delete_book_with_history(client, data):
    login(client, "lib1")
    circulation.borrow_books(data["m1"], ["T-001"], data["librarian"])
    client.post(f"/books/{data['book'].id}/delete")
    assert db.session.get(Book, data["book"].id) is not None


def test_delete_unused_book(client, data):
    login(client, "lib1")
    book = Book(title="ลบได้", author="a")
    db.session.add(book)
    db.session.commit()
    client.post(f"/books/{book.id}/delete")
    assert db.session.get(Book, book.id) is None


# ---------- สมาชิก ----------
def test_add_member_with_account(client, data):
    login(client, "lib1")
    r = client.post("/members/new", data={
        "member_code": "T100", "first_name": "ครู", "last_name": "ใจดี", "member_type": "teacher",
        "joined_at": "2026-01-05", "status": "active", "create_account": "y",
        "account_password": "Teach3rPass"})
    assert r.status_code == 302
    member = Member.query.filter_by(member_code="T100").first()
    assert member.user.role == "member" and member.user.must_change_password
    dup = client.post("/members/new", data={
        "member_code": "t100", "first_name": "a", "last_name": "b", "member_type": "staff",
        "joined_at": "2026-01-05", "status": "active"})
    assert dup.status_code == 200 and "ถูกใช้งานแล้ว".encode() in dup.data


def test_suspended_member_cannot_borrow(data):
    data["m1"].status = "suspended"
    db.session.commit()
    with pytest.raises(CirculationError, match="ระงับ"):
        circulation.borrow_books(data["m1"], ["T-001"], data["librarian"])


# ---------- ยืม-คืน ----------
def test_borrow_and_return(client, data):
    login(client, "lib1")
    r = client.post("/borrowing/new", data={"member_code": "S001", "copy_code": ["T-001", "T-002"]})
    assert r.status_code == 302
    b = Borrowing.query.one()
    assert len(b.details) == 2 and b.due_date == today() + timedelta(days=7)
    assert {c.status for c in BookCopy.query} == {"borrowed"}
    client.post(f"/borrowing/items/{b.details[0].id}/return")
    assert db.session.get(BookCopy, b.details[0].copy_id).status == "available"
    assert db.session.get(Borrowing, b.id).status == "active"
    client.post(f"/borrowing/{b.id}/return-all")
    assert db.session.get(Borrowing, b.id).status == "returned"
    assert Fine.query.count() == 0


def test_cannot_borrow_unavailable_or_unknown(data):
    circulation.borrow_books(data["m1"], ["T-001"], data["librarian"])
    with pytest.raises(CirculationError, match="ไม่พร้อมให้ยืม"):
        circulation.borrow_books(data["m2"], ["T-001"], data["librarian"])
    with pytest.raises(CirculationError, match="ไม่พบรหัสเล่ม"):
        circulation.borrow_books(data["m2"], ["NOPE"], data["librarian"])
    assert BorrowingDetail.query.count() == 1  # ไม่มีรายการค้างจากความล้มเหลว


def test_failed_multi_borrow_rolls_back(data):
    circulation.borrow_books(data["m1"], ["T-001"], data["librarian"])
    with pytest.raises(CirculationError):
        circulation.borrow_books(data["m2"], ["T-002", "T-001"], data["librarian"])
    assert db.session.get(BookCopy, BookCopy.query.filter_by(copy_code="T-002").one().id).status == "available"
    assert Borrowing.query.count() == 1


def test_borrow_limit(data):
    SystemSetting.set("max_books_student", 1)
    db.session.commit()
    with pytest.raises(CirculationError, match="สูงสุด 1"):
        circulation.borrow_books(data["m1"], ["T-001", "T-002"], data["librarian"])


def test_atomic_copy_claim_prevents_double_loan(data):
    """จำลองคำขอซ้อน: เล่มถูกเปลี่ยนเป็น borrowed ระหว่างตรวจสอบ -> ต้องไม่ยืมซ้ำ"""
    copy = BookCopy.query.filter_by(copy_code="T-001").one()
    db.session.execute(db.update(BookCopy).where(BookCopy.id == copy.id).values(status="borrowed"))
    db.session.commit()
    with pytest.raises(CirculationError):
        circulation.borrow_books(data["m1"], ["T-001"], data["librarian"])


def test_duplicate_active_loan_blocked_by_index(data):
    b = circulation.borrow_books(data["m1"], ["T-001"], data["librarian"])
    db.session.add(BorrowingDetail(borrowing_id=b.id, copy_id=b.details[0].copy_id, status="borrowed"))
    with pytest.raises(Exception):
        db.session.commit()
    db.session.rollback()


def test_cancel_borrowing_same_day(data):
    b = circulation.borrow_books(data["m1"], ["T-001"], data["librarian"])
    circulation.cancel_borrowing(b)
    assert b.status == "cancelled"
    assert BookCopy.query.filter_by(copy_code="T-001").one().status == "available"
    b2 = circulation.borrow_books(data["m1"], ["T-001"], data["librarian"])
    circulation.return_all(b2, data["librarian"])
    with pytest.raises(CirculationError):
        circulation.cancel_borrowing(b2)


# ---------- ค่าปรับ ----------
def test_fine_calculation(app):
    from datetime import date
    assert circulation.calc_fine(date(2026, 1, 1), date(2026, 1, 1)) == (0, 0)
    days, amount = circulation.calc_fine(date(2026, 1, 1), date(2026, 1, 11))
    assert days == 10 and amount == 50  # 5 บาท/วัน ตามค่าเริ่มต้น


def _make_overdue(borrowing, days):
    borrowing.due_date = today() - timedelta(days=days)
    db.session.commit()


def test_overdue_return_creates_fine_and_payment(client, data):
    b = circulation.borrow_books(data["m1"], ["T-001"], data["librarian"])
    _make_overdue(b, 4)
    assert b.is_overdue
    fines = circulation.return_all(b, data["librarian"])
    assert fines[0].amount == 20 and fines[0].days_overdue == 4 and fines[0].status == "unpaid"
    assert circulation.outstanding_fines(data["m1"]) == 20
    # มีค่าปรับค้าง -> ยืมไม่ได้
    with pytest.raises(CirculationError, match="ค่าปรับค้าง"):
        circulation.borrow_books(data["m1"], ["T-001"], data["librarian"])
    login(client, "lib1")
    client.post(f"/fines/{fines[0].id}/pay", data={"amount": "5", "method": "cash"})
    fine = db.session.get(Fine, fines[0].id)
    assert fine.status == "partial" and fine.balance == 15
    over = client.post(f"/fines/{fine.id}/pay", data={"amount": "100"})
    assert db.session.get(Fine, fine.id).paid_amount == 5
    client.post(f"/fines/{fine.id}/pay", data={"amount": "15"})
    assert db.session.get(Fine, fine.id).status == "paid"
    assert circulation.outstanding_fines(data["m1"]) == 0


def test_fine_rate_configurable(data):
    SystemSetting.set("fine_per_day", "10.50")
    db.session.commit()
    b = circulation.borrow_books(data["m1"], ["T-001"], data["librarian"])
    _make_overdue(b, 2)
    assert circulation.return_all(b, data["librarian"])[0].amount == 21


def test_overdue_blocks_new_borrow(data):
    b = circulation.borrow_books(data["m1"], ["T-001"], data["librarian"])
    _make_overdue(b, 1)
    with pytest.raises(CirculationError, match="เกินกำหนด"):
        circulation.borrow_books(data["m1"], ["T-002"], data["librarian"])


def test_lost_book_fine(data):
    data["book"].price = 300
    db.session.commit()
    b = circulation.borrow_books(data["m1"], ["T-001"], data["librarian"])
    fine = circulation.return_detail(b.details[0], data["librarian"], lost=True)
    assert fine.amount == 300 and fine.fine_type == "lost"
    assert BookCopy.query.filter_by(copy_code="T-001").one().status == "lost"


def test_only_admin_can_waive(client, data):
    b = circulation.borrow_books(data["m1"], ["T-001"], data["librarian"])
    _make_overdue(b, 2)
    fine = circulation.return_all(b, data["librarian"])[0]
    login(client, "lib1")
    assert client.post(f"/fines/{fine.id}/waive").status_code == 403
    client.post("/logout")
    login(client, "admin1")
    client.post(f"/fines/{fine.id}/waive")
    assert db.session.get(Fine, fine.id).status == "waived"


# ---------- จองหนังสือ ----------
def test_reservation_queue_flow(client, data):
    circulation.borrow_books(data["m1"], ["T-001", "T-002"], data["librarian"])
    login(client, "S002")
    book_id = data["book"].id
    client.post("/reservations/create", data={"book_id": book_id})
    res = Reservation.query.one()
    assert res.status == "waiting" and res.queue_position == 1
    client.post("/reservations/create", data={"book_id": book_id})  # จองซ้ำ
    assert Reservation.query.count() == 1
    # คืนเล่ม -> กันไว้ให้ผู้จอง และแจ้งเตือน
    b = Borrowing.query.one()
    circulation.return_detail(b.details[0], data["librarian"])
    res = db.session.get(Reservation, res.id)
    assert res.status == "ready" and res.copy.status == "reserved"
    assert Notification.query.filter_by(user_id=data["student2"].id, kind="reservation_ready").count() == 1
    # ผู้อื่นยืมเล่มที่กันไว้ไม่ได้ แต่ผู้จองยืมได้
    with pytest.raises(CirculationError):
        circulation.borrow_books(data["m1"], [res.copy.copy_code], data["librarian"])
    circulation.borrow_books(data["m2"], [res.copy.copy_code], data["librarian"])
    assert db.session.get(Reservation, res.id).status == "fulfilled"


def test_cannot_reserve_when_available(client, data):
    login(client, "S001")
    client.post("/reservations/create", data={"book_id": data["book"].id})
    assert Reservation.query.count() == 0


def test_cancel_ready_reservation_passes_to_next(data):
    circulation.borrow_books(data["m1"], ["T-001", "T-002"], data["librarian"])
    third = Member(member_code="S003", first_name="c", last_name="c", member_type="student")
    db.session.add(third)
    db.session.commit()
    from app.services.reservations import cancel_reservation, create_reservation
    r2 = create_reservation(data["m2"], data["book"])
    r3 = create_reservation(third, data["book"])
    assert r3.queue_position == 2
    circulation.return_all(Borrowing.query.one(), data["librarian"])
    assert db.session.get(Reservation, r2.id).status == "ready"
    cancel_reservation(db.session.get(Reservation, r2.id))
    assert db.session.get(Reservation, r3.id).status == "ready"


def test_expired_reservation(data):
    circulation.borrow_books(data["m1"], ["T-001", "T-002"], data["librarian"])
    from app.services.reservations import create_reservation, expire_reservations
    res = create_reservation(data["m2"], data["book"])
    circulation.return_all(Borrowing.query.one(), data["librarian"])
    res = db.session.get(Reservation, res.id)
    res.hold_until = today() - timedelta(days=1)
    db.session.commit()
    assert expire_reservations() == 1
    assert db.session.get(Reservation, res.id).status == "expired"
    assert {c.status for c in BookCopy.query} == {"available"}


# ---------- แจ้งเตือน ----------
def test_due_notifications_are_not_duplicated(client, data):
    b = circulation.borrow_books(data["m1"], ["T-001"], data["librarian"])
    _make_overdue(b, 3)
    login(client, "S001")
    client.get("/notifications/")
    client.get("/notifications/")
    assert Notification.query.filter_by(user_id=data["student1"].id, kind="overdue").count() == 1
    assert Notification.query.filter_by(user_id=data["librarian"].id, kind="overdue").count() == 1


# ---------- Dashboard / รายงาน ----------
def test_dashboard_uses_real_data(client, data):
    login(client, "lib1")
    html = client.get("/").get_data(as_text=True)
    assert "ยังไม่มีข้อมูลการยืม" in html
    b = circulation.borrow_books(data["m1"], ["T-001"], data["librarian"])
    _make_overdue(b, 2)
    html = client.get("/").get_data(as_text=True)
    assert "monthly-chart" in html and b.borrow_no in html
    from app.routes.dashboard import staff_stats
    stats = staff_stats()
    assert stats["total_books"] == 1 and stats["total_copies"] == 2
    assert stats["available"] == 1 and stats["borrowed"] == 1
    assert stats["borrowed_today"] == 1 and stats["overdue"] == 1 and stats["members"] == 2


def test_member_dashboard(client, data):
    circulation.borrow_books(data["m1"], ["T-001"], data["librarian"])
    login(client, "S001")
    r = client.get("/")
    assert r.status_code == 200 and "ฟิสิกส์พื้นฐาน" in r.get_data(as_text=True)


@pytest.mark.parametrize("name", ["books", "popular", "daily", "monthly", "members", "overdue", "fines"])
def test_reports_render_and_export(client, data, name):
    b = circulation.borrow_books(data["m1"], ["T-001"], data["librarian"])
    _make_overdue(b, 2)
    circulation.return_all(b, data["librarian"])
    login(client, "lib1")
    assert client.get(f"/reports/{name}").status_code == 200
    csv_r = client.get(f"/reports/{name}?format=csv")
    assert csv_r.status_code == 200 and csv_r.data.startswith(b"\xef\xbb\xbf")
    xl = client.get(f"/reports/{name}?format=xlsx")
    assert xl.status_code == 200 and xl.data[:2] == b"PK"
    assert client.get("/reports/unknown").status_code == 404


def test_reports_content(client, data):
    b = circulation.borrow_books(data["m1"], ["T-001"], data["librarian"])
    _make_overdue(b, 2)
    circulation.return_all(b, data["librarian"])
    login(client, "lib1")
    assert "S001" in client.get("/reports/fines").get_data(as_text=True)
    assert "10.00" in client.get("/reports/fines").get_data(as_text=True)


# ---------- ตั้งค่าระบบ / ผู้ใช้ ----------
def test_settings_update(client, data):
    login(client, "admin1")
    form = {"school_name": "ม.ทดสอบ", "library_name": "ห้องสมุด", "fine_per_day": "7.5",
            "reservation_hold_days": "5", "due_soon_days": "3", "block_on_unpaid_fines": "on"}
    for kind in ("student", "teacher", "staff"):
        form[f"max_books_{kind}"] = "4"
        form[f"loan_days_{kind}"] = "10"
    r = client.post("/settings/", data=form)
    assert r.status_code == 302
    assert SystemSetting.get("school_name") == "ม.ทดสอบ"
    assert SystemSetting.get_decimal("fine_per_day") == 7.5
    bad = dict(form, fine_per_day="abc")
    assert client.post("/settings/", data=bad).status_code == 200


def test_user_management_protects_last_admin(client, data):
    login(client, "admin1")
    admin = data["admin"]
    r = client.post(f"/settings/users/{admin.id}/edit", data={
        "username": "admin1", "full_name": "A", "role": "librarian", "member_id": 0, "is_enabled": "y"})
    assert db.session.get(User, admin.id).role == "admin"
    r = client.post("/settings/users/new", data={
        "username": "newlib", "full_name": "N", "role": "librarian", "member_id": 0,
        "is_enabled": "y", "password": "Secret123"})
    assert r.status_code == 302 and User.query.filter_by(username="newlib").first().must_change_password


def test_error_pages(client, data):
    assert "ไม่พบหน้า".encode() in client.get("/nope").data
    login(client, "S001")
    assert "ไม่มีสิทธิ์".encode() in client.get("/members/").data


# ---------- Smoke test: เปิดทุกหน้าที่มี ----------
def test_every_page_renders(client, data):
    from app.services.reservations import create_reservation
    b = circulation.borrow_books(data["m1"], ["T-001", "T-002"], data["librarian"])
    create_reservation(data["m2"], data["book"])
    _make_overdue(b, 3)
    circulation.return_detail(b.details[0], data["librarian"])
    fine = Fine.query.one()
    ids = {"book_id": data["book"].id, "member_id": data["m1"].id, "borrowing_id": b.id,
           "user_id": data["student1"].id, "category_id": data["book"].category_id}
    staff_pages = [
        "/", "/books/", f"/books/{ids['book_id']}", f"/books/{ids['book_id']}/edit", "/books/new",
        "/books/categories", "/members/", f"/members/{ids['member_id']}", f"/members/{ids['member_id']}/edit",
        "/members/new", "/members/search?q=S0", "/books/copies/search?q=T-", "/borrowing/",
        f"/borrowing/{ids['borrowing_id']}", "/borrowing/new", "/fines/", "/fines/?status=outstanding",
        "/reservations/", "/reservations/?status=active", "/notifications/", "/reports/", "/profile",
        "/change-password", "/borrowing/?status=overdue&q=T-001", "/fines/?q=S001",
    ]
    admin_pages = ["/settings/", "/settings/users", f"/settings/users/{ids['user_id']}/edit",
                   "/settings/users/new", "/settings/activity"]
    login(client, "admin1")
    for url in staff_pages + admin_pages:
        r = client.get(url)
        assert r.status_code == 200, f"{url} -> {r.status_code}"
    client.post("/logout")
    login(client, "S002")
    for url in ["/", "/books/", f"/books/{ids['book_id']}", "/reservations/", "/notifications/", "/members/me", "/profile"]:
        r = client.get(url, follow_redirects=True)
        assert r.status_code == 200, f"{url} -> {r.status_code}"
    assert fine.amount == 15
