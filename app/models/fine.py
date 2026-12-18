from decimal import Decimal

from ..extensions import db
from ..utils.helpers import now
from .mixins import TimestampMixin
from .types import Money


class Fine(TimestampMixin, db.Model):
    __tablename__ = "fines"

    id = db.Column(db.Integer, primary_key=True)
    member_id = db.Column(
        db.Integer, db.ForeignKey("members.id"), nullable=False, index=True
    )
    # 1 รายการคืน มีค่าปรับได้ 1 รายการ
    detail_id = db.Column(db.Integer, db.ForeignKey("borrowing_details.id"), unique=True)
    fine_type = db.Column(db.String(20), nullable=False, default="overdue")
    days_overdue = db.Column(db.Integer, nullable=False, default=0)
    amount = db.Column(Money, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="unpaid", index=True)
    note = db.Column(db.String(255))

    member = db.relationship("Member", back_populates="fines")
    detail = db.relationship("BorrowingDetail", back_populates="fine")
    payments = db.relationship(
        "Payment", back_populates="fine", cascade="all, delete-orphan",
        order_by="Payment.id",
    )

    @property
    def paid_amount(self):
        return sum((p.amount for p in self.payments), Decimal("0.00"))

    @property
    def balance(self):
        if self.status == "waived":
            return Decimal("0.00")
        return max(self.amount - self.paid_amount, Decimal("0.00"))

    def refresh_status(self):
        """อัปเดตสถานะจากยอดที่ชำระแล้ว (ไม่แตะรายการที่ยกเว้น)"""
        if self.status == "waived":
            return
        paid = self.paid_amount
        if paid >= self.amount:
            self.status = "paid"
        elif paid > 0:
            self.status = "partial"
        else:
            self.status = "unpaid"


class Payment(TimestampMixin, db.Model):
    __tablename__ = "payments"

    id = db.Column(db.Integer, primary_key=True)
    fine_id = db.Column(
        db.Integer, db.ForeignKey("fines.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    amount = db.Column(Money, nullable=False)
    method = db.Column(db.String(20), nullable=False, default="cash")
    received_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    paid_at = db.Column(db.DateTime, nullable=False, default=now, index=True)
    note = db.Column(db.String(255))

    fine = db.relationship("Fine", back_populates="payments")
    received_by = db.relationship("User", foreign_keys=[received_by_id])
