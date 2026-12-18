from ..extensions import db
from ..utils.helpers import now


class Notification(db.Model):
    __tablename__ = "notifications"
    __table_args__ = (
        # กันแจ้งเตือนเรื่องเดิมซ้ำ
        db.UniqueConstraint("user_id", "dedupe_key", name="uq_notification_dedupe"),
        db.Index("ix_notifications_user_read", "user_id", "is_read"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    kind = db.Column(db.String(30), nullable=False, default="info")
    title = db.Column(db.String(150), nullable=False)
    message = db.Column(db.String(500), nullable=False)
    link = db.Column(db.String(255))
    is_read = db.Column(db.Boolean, nullable=False, default=False)
    dedupe_key = db.Column(db.String(100))
    created_at = db.Column(db.DateTime, nullable=False, default=now, index=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=now, onupdate=now)

    user = db.relationship("User", back_populates="notifications")
