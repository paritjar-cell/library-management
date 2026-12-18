from sqlalchemy import Index, text

from ..extensions import db
from .mixins import TimestampMixin


class Reservation(TimestampMixin, db.Model):
    __tablename__ = "reservations"
    __table_args__ = (
        # สมาชิก 1 คนจองหนังสือเรื่องเดียวกันได้ครั้งละ 1 รายการที่ยังใช้งานอยู่
        Index(
            "uq_active_reservation", "member_id", "book_id", unique=True,
            sqlite_where=text("status IN ('waiting', 'ready')"),
            postgresql_where=text("status IN ('waiting', 'ready')"),
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    book_id = db.Column(
        db.Integer, db.ForeignKey("books.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    member_id = db.Column(
        db.Integer, db.ForeignKey("members.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    status = db.Column(db.String(20), nullable=False, default="waiting", index=True)
    # เล่มที่กันไว้ให้เมื่อสถานะเป็น ready
    copy_id = db.Column(db.Integer, db.ForeignKey("book_copies.id", ondelete="SET NULL"))
    hold_until = db.Column(db.Date)

    book = db.relationship("Book", back_populates="reservations")
    member = db.relationship("Member", back_populates="reservations")
    copy = db.relationship("BookCopy")

    @property
    def is_active(self):
        return self.status in ("waiting", "ready")

    @property
    def queue_position(self):
        """ลำดับคิว (เฉพาะสถานะ waiting) เรียงตามเวลาจอง"""
        if self.status != "waiting":
            return None
        ahead = Reservation.query.filter(
            Reservation.book_id == self.book_id,
            Reservation.status == "waiting",
            db.or_(
                Reservation.created_at < self.created_at,
                db.and_(Reservation.created_at == self.created_at, Reservation.id < self.id),
            ),
        ).count()
        return ahead + 1
