from sqlalchemy import Index, text

from ..extensions import db
from ..utils.helpers import now, today
from .mixins import TimestampMixin


class Borrowing(TimestampMixin, db.Model):
    """ใบยืม 1 ใบ ยืมได้หลายเล่ม (borrowing_details)"""
    __tablename__ = "borrowings"

    id = db.Column(db.Integer, primary_key=True)
    borrow_no = db.Column(db.String(40), nullable=False, unique=True, index=True)
    member_id = db.Column(
        db.Integer, db.ForeignKey("members.id"), nullable=False, index=True
    )
    issued_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    borrowed_at = db.Column(db.DateTime, nullable=False, default=now, index=True)
    due_date = db.Column(db.Date, nullable=False, index=True)
    status = db.Column(db.String(20), nullable=False, default="active", index=True)
    notes = db.Column(db.String(255))

    member = db.relationship("Member", back_populates="borrowings")
    issued_by = db.relationship("User", foreign_keys=[issued_by_id])
    details = db.relationship(
        "BorrowingDetail", back_populates="borrowing", cascade="all, delete-orphan",
        order_by="BorrowingDetail.id",
    )

    @property
    def open_items(self):
        return [d for d in self.details if d.status == "borrowed"]

    @property
    def is_overdue(self):
        return self.status == "active" and self.due_date < today() and bool(self.open_items)


class BorrowingDetail(TimestampMixin, db.Model):
    __tablename__ = "borrowing_details"
    __table_args__ = (
        # กันเล่มเดียวกันถูกยืมซ้อนกัน แม้มีคำขอพร้อมกัน (Partial Unique Index)
        Index(
            "uq_active_copy_loan", "copy_id", unique=True,
            sqlite_where=text("status = 'borrowed'"),
            postgresql_where=text("status = 'borrowed'"),
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    borrowing_id = db.Column(
        db.Integer, db.ForeignKey("borrowings.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    copy_id = db.Column(
        db.Integer, db.ForeignKey("book_copies.id"), nullable=False, index=True
    )
    status = db.Column(db.String(20), nullable=False, default="borrowed", index=True)
    returned_at = db.Column(db.DateTime, index=True)
    received_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))

    borrowing = db.relationship("Borrowing", back_populates="details")
    copy = db.relationship("BookCopy", back_populates="details")
    received_by = db.relationship("User", foreign_keys=[received_by_id])
    fine = db.relationship("Fine", back_populates="detail", uselist=False)

    @property
    def due_date(self):
        return self.borrowing.due_date

    @property
    def is_overdue(self):
        return self.status == "borrowed" and self.due_date < today()

    @property
    def days_overdue(self):
        if self.status == "borrowed":
            return max((today() - self.due_date).days, 0)
        if self.returned_at:
            return max((self.returned_at.date() - self.due_date).days, 0)
        return 0
