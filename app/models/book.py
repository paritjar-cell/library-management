from decimal import Decimal

from ..extensions import db
from .mixins import TimestampMixin
from .types import Money


class Book(TimestampMixin, db.Model):
    """ข้อมูลหนังสือ (ระดับชื่อเรื่อง) แยกจากเล่มจริง (BookCopy)"""
    __tablename__ = "books"

    id = db.Column(db.Integer, primary_key=True)
    isbn = db.Column(db.String(20), unique=True, index=True)
    title = db.Column(db.String(255), nullable=False, index=True)
    author = db.Column(db.String(160), nullable=False, index=True)
    publisher = db.Column(db.String(160))
    publish_year = db.Column(db.Integer)
    category_id = db.Column(
        db.Integer, db.ForeignKey("categories.id", ondelete="SET NULL"), index=True
    )
    description = db.Column(db.Text)
    cover_image = db.Column(db.String(255))
    price = db.Column(Money, nullable=False, default=Decimal("0.00"))

    category = db.relationship("Category", back_populates="books")
    copies = db.relationship(
        "BookCopy", back_populates="book", cascade="all, delete-orphan",
        order_by="BookCopy.copy_code",
    )
    reservations = db.relationship(
        "Reservation", back_populates="book", cascade="all, delete-orphan"
    )

    @property
    def total_copies(self):
        return len(self.copies)

    def count_status(self, status):
        return sum(1 for c in self.copies if c.status == status)

    @property
    def available_copies(self):
        return self.count_status("available")


class BookCopy(TimestampMixin, db.Model):
    """หนังสือแต่ละเล่มจริง มีรหัสเล่มและสถานะของตัวเอง"""
    __tablename__ = "book_copies"

    id = db.Column(db.Integer, primary_key=True)
    book_id = db.Column(
        db.Integer, db.ForeignKey("books.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    copy_code = db.Column(db.String(30), nullable=False, unique=True, index=True)
    status = db.Column(db.String(20), nullable=False, default="available", index=True)
    notes = db.Column(db.String(255))

    book = db.relationship("Book", back_populates="copies")
    details = db.relationship("BorrowingDetail", back_populates="copy")
