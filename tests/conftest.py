import pytest

from app import create_app
from app.extensions import db as _db
from app.models import Book, BookCopy, Category, Member, SystemSetting, User


@pytest.fixture()
def app():
    app = create_app("config.TestConfig")
    with app.app_context():
        _db.create_all()
        SystemSetting.seed_defaults()
        yield app
        _db.session.remove()
        _db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def make_user(username, role, password="Passw0rd1", member=None, **kw):
    user = User(username=username, full_name=username.title(), role=role,
                member_id=member.id if member else None, **kw)
    user.set_password(password)
    _db.session.add(user)
    _db.session.commit()
    return user


@pytest.fixture()
def data(app):
    """ข้อมูลตัวอย่างสำหรับทดสอบ"""
    cat = Category(name="วิทยาศาสตร์")
    book = Book(title="ฟิสิกส์พื้นฐาน", author="สมชาย ใจดี", isbn="9781234567897", category=cat)
    book.copies = [BookCopy(copy_code="T-001", status="available"),
                   BookCopy(copy_code="T-002", status="available")]
    m1 = Member(member_code="S001", first_name="สมหญิง", last_name="รักเรียน", member_type="student")
    m2 = Member(member_code="S002", first_name="สมศักดิ์", last_name="ขยัน", member_type="student")
    _db.session.add_all([cat, book, m1, m2])
    _db.session.commit()
    return {
        "book": book, "m1": m1, "m2": m2,
        "admin": make_user("admin1", "admin"),
        "librarian": make_user("lib1", "librarian"),
        "student1": make_user("S001", "member", member=m1),
        "student2": make_user("S002", "member", member=m2),
    }


def login(client, username, password="Passw0rd1"):
    return client.post("/login", data={"username": username, "password": password}, follow_redirects=True)
