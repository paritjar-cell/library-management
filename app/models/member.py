from ..extensions import db
from ..utils.helpers import today
from .mixins import TimestampMixin


class Member(TimestampMixin, db.Model):
    __tablename__ = "members"

    id = db.Column(db.Integer, primary_key=True)
    member_code = db.Column(db.String(30), nullable=False, unique=True, index=True)
    first_name = db.Column(db.String(80), nullable=False)
    last_name = db.Column(db.String(80), nullable=False)
    member_type = db.Column(db.String(20), nullable=False, default="student", index=True)
    email = db.Column(db.String(120))
    phone = db.Column(db.String(30))
    department = db.Column(db.String(120))  # ห้องเรียน / คณะ / แผนก
    address = db.Column(db.Text)
    status = db.Column(db.String(20), nullable=False, default="active", index=True)
    joined_at = db.Column(db.Date, nullable=False, default=today)
    notes = db.Column(db.Text)

    user = db.relationship("User", back_populates="member", uselist=False)
    borrowings = db.relationship("Borrowing", back_populates="member")
    fines = db.relationship("Fine", back_populates="member")
    reservations = db.relationship(
        "Reservation", back_populates="member", cascade="all, delete-orphan"
    )

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"

    def __repr__(self):
        return f"<Member {self.member_code}>"
