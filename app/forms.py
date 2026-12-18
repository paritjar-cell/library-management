"""ฟอร์มทั้งหมด (Flask-WTF: ตรวจสอบข้อมูลและป้องกัน CSRF)"""
import re

from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, FileField
from wtforms import (
    BooleanField, DateField, IntegerField, PasswordField, SelectField,
    StringField, TextAreaField, DecimalField,
)
from wtforms.validators import (
    DataRequired, Email, EqualTo, Length, NumberRange, Optional, Regexp, ValidationError,
)

from .constants import MEMBER_TYPES, ROLES
from .extensions import db
from .models import Book, Category, Member, User

PASSWORD_HINT = "รหัสผ่านต้องยาวอย่างน้อย 8 ตัวอักษร และมีทั้งตัวอักษรและตัวเลข"


def strong_password(form, field):
    value = field.data or ""
    if len(value) < 8 or not re.search(r"[A-Za-z]", value) or not re.search(r"\d", value):
        raise ValidationError(PASSWORD_HINT)


def clean_str(value):
    """ตัดช่องว่าง และแปลงสตริงว่างเป็น None"""
    value = (value or "").strip()
    return value or None


class LoginForm(FlaskForm):
    username = StringField("ชื่อผู้ใช้", validators=[DataRequired("กรุณากรอกชื่อผู้ใช้"), Length(max=50)])
    password = PasswordField("รหัสผ่าน", validators=[DataRequired("กรุณากรอกรหัสผ่าน")])


class ChangePasswordForm(FlaskForm):
    current_password = PasswordField("รหัสผ่านปัจจุบัน", validators=[DataRequired("กรุณากรอกรหัสผ่านปัจจุบัน")])
    new_password = PasswordField("รหัสผ่านใหม่", validators=[DataRequired("กรุณากรอกรหัสผ่านใหม่"), strong_password])
    confirm_password = PasswordField(
        "ยืนยันรหัสผ่านใหม่",
        validators=[DataRequired("กรุณายืนยันรหัสผ่านใหม่"), EqualTo("new_password", "รหัสผ่านไม่ตรงกัน")],
    )


class ProfileForm(FlaskForm):
    full_name = StringField("ชื่อ-นามสกุล", validators=[DataRequired("กรุณากรอกชื่อ"), Length(max=120)])
    email = StringField("อีเมล", validators=[Optional(), Email("รูปแบบอีเมลไม่ถูกต้อง"), Length(max=120)])

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def validate_email(self, field):
        email = clean_str(field.data)
        if email:
            other = User.query.filter(User.email == email, User.id != self.user.id).first()
            if other:
                raise ValidationError("อีเมลนี้ถูกใช้งานแล้ว")


class UserForm(FlaskForm):
    username = StringField(
        "ชื่อผู้ใช้",
        validators=[
            DataRequired("กรุณากรอกชื่อผู้ใช้"), Length(min=3, max=50),
            Regexp(r"^[A-Za-z0-9_.-]+$", message="ใช้ได้เฉพาะ A-Z, 0-9, _ . -"),
        ],
    )
    full_name = StringField("ชื่อ-นามสกุล", validators=[DataRequired("กรุณากรอกชื่อ"), Length(max=120)])
    email = StringField("อีเมล", validators=[Optional(), Email("รูปแบบอีเมลไม่ถูกต้อง"), Length(max=120)])
    role = SelectField("สิทธิ์การใช้งาน", choices=ROLES)
    member_id = SelectField("เชื่อมกับสมาชิก", coerce=int, default=0, choices=[(0, "- ไม่เชื่อม -")])
    is_enabled = BooleanField("เปิดใช้งานบัญชี", default=True)
    password = PasswordField("รหัสผ่าน", validators=[Optional()])

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def validate_username(self, field):
        other = User.query.filter(
            db.func.lower(User.username) == field.data.strip().lower()
        ).first()
        if other and (self.user is None or other.id != self.user.id):
            raise ValidationError("ชื่อผู้ใช้นี้ถูกใช้งานแล้ว")

    def validate_email(self, field):
        email = clean_str(field.data)
        if email:
            other = User.query.filter(User.email == email).first()
            if other and (self.user is None or other.id != self.user.id):
                raise ValidationError("อีเมลนี้ถูกใช้งานแล้ว")

    def validate_password(self, field):
        if self.user is None and not field.data:
            raise ValidationError("กรุณากำหนดรหัสผ่าน")
        if field.data:
            strong_password(self, field)

    def validate_member_id(self, field):
        if self.role.data == "member" and not field.data:
            raise ValidationError("บัญชีสมาชิกต้องเชื่อมกับข้อมูลสมาชิก")


class CategoryForm(FlaskForm):
    name = StringField("ชื่อหมวดหมู่", validators=[DataRequired("กรุณากรอกชื่อหมวดหมู่"), Length(max=100)])
    description = StringField("คำอธิบาย", validators=[Optional(), Length(max=255)])


def normalize_isbn(value):
    return re.sub(r"[\s-]", "", value or "").upper()


class BookForm(FlaskForm):
    title = StringField("ชื่อหนังสือ", validators=[DataRequired("กรุณากรอกชื่อหนังสือ"), Length(max=255)])
    isbn = StringField("ISBN", validators=[Optional(), Length(max=20)])
    author = StringField("ผู้แต่ง", validators=[DataRequired("กรุณากรอกชื่อผู้แต่ง"), Length(max=160)])
    publisher = StringField("สำนักพิมพ์", validators=[Optional(), Length(max=160)])
    publish_year = IntegerField(
        "ปีที่พิมพ์", validators=[Optional(), NumberRange(1000, 2600, "ปีที่พิมพ์ไม่ถูกต้อง")]
    )
    category_id = SelectField("หมวดหมู่", coerce=int, default=0, choices=[(0, "- ไม่ระบุ -")])
    price = DecimalField(
        "ราคา (บาท)", places=2, default=0,
        validators=[Optional(), NumberRange(0, 1000000, "ราคาไม่ถูกต้อง")],
    )
    description = TextAreaField("รายละเอียด", validators=[Optional(), Length(max=3000)])
    cover = FileField(
        "รูปปกหนังสือ",
        validators=[FileAllowed(["jpg", "jpeg", "png", "webp"], "รองรับเฉพาะไฟล์ JPG, PNG, WEBP")],
    )
    remove_cover = BooleanField("ลบรูปปกเดิม")
    initial_copies = IntegerField(
        "จำนวนเล่มเริ่มต้น", default=1,
        validators=[Optional(), NumberRange(0, 100, "จำนวนเล่มต้องอยู่ระหว่าง 0-100")],
    )

    def __init__(self, *args, book=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.book = book
        self.category_id.choices = [(0, "- ไม่ระบุ -")] + [
            (c.id, c.name) for c in Category.query.order_by(Category.name)
        ]

    def validate_isbn(self, field):
        isbn = normalize_isbn(field.data)
        if not isbn:
            return
        if not re.fullmatch(r"(\d{9}[\dX]|\d{13})", isbn):
            raise ValidationError("ISBN ต้องเป็นตัวเลข 10 หรือ 13 หลัก")
        other = Book.query.filter(Book.isbn == isbn).first()
        if other and (self.book is None or other.id != self.book.id):
            raise ValidationError("ISBN นี้มีในระบบแล้ว")


class MemberForm(FlaskForm):
    member_code = StringField(
        "รหัสสมาชิก / รหัสนักเรียน",
        validators=[
            DataRequired("กรุณากรอกรหัสสมาชิก"), Length(max=30),
            Regexp(r"^[A-Za-z0-9_.-]+$", message="ใช้ได้เฉพาะ A-Z, 0-9, _ . -"),
        ],
    )
    first_name = StringField("ชื่อ", validators=[DataRequired("กรุณากรอกชื่อ"), Length(max=80)])
    last_name = StringField("นามสกุล", validators=[DataRequired("กรุณากรอกนามสกุล"), Length(max=80)])
    member_type = SelectField("ประเภทสมาชิก", choices=MEMBER_TYPES)
    email = StringField("อีเมล", validators=[Optional(), Email("รูปแบบอีเมลไม่ถูกต้อง"), Length(max=120)])
    phone = StringField(
        "เบอร์โทรศัพท์",
        validators=[Optional(), Length(max=30), Regexp(r"^[0-9+\-\s()]*$", message="เบอร์โทรไม่ถูกต้อง")],
    )
    department = StringField("ห้องเรียน / คณะ / แผนก", validators=[Optional(), Length(max=120)])
    address = TextAreaField("ที่อยู่", validators=[Optional(), Length(max=500)])
    joined_at = DateField("วันที่สมัครสมาชิก", validators=[DataRequired("กรุณาเลือกวันที่")])
    status = SelectField("สถานะ", choices=[("active", "ใช้งาน"), ("suspended", "ระงับ")])
    notes = TextAreaField("หมายเหตุ", validators=[Optional(), Length(max=500)])
    create_account = BooleanField("สร้างบัญชีเข้าสู่ระบบให้สมาชิก (ชื่อผู้ใช้ = รหัสสมาชิก)")
    account_password = PasswordField("รหัสผ่านเริ่มต้น", validators=[Optional()])

    def __init__(self, *args, member=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.member = member

    def validate_member_code(self, field):
        other = Member.query.filter(
            db.func.lower(Member.member_code) == field.data.strip().lower()
        ).first()
        if other and (self.member is None or other.id != self.member.id):
            raise ValidationError("รหัสสมาชิกนี้ถูกใช้งานแล้ว")

    def validate_account_password(self, field):
        if self.create_account.data and self.member is None:
            if not field.data:
                raise ValidationError("กรุณากำหนดรหัสผ่านเริ่มต้น")
            strong_password(self, field)
            if User.query.filter(
                db.func.lower(User.username) == self.member_code.data.strip().lower()
            ).first():
                raise ValidationError("มีบัญชีผู้ใช้ชื่อเดียวกับรหัสสมาชิกอยู่แล้ว")

