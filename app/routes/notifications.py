from flask import Blueprint, current_app, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from ..extensions import db
from ..models import Notification
from ..services.notifications import refresh_due_notifications
from ..utils.helpers import safe_next_url

bp = Blueprint("notifications", __name__, url_prefix="/notifications")


@bp.route("/")
@login_required
def index():
    refresh_due_notifications()
    page = request.args.get("page", 1, type=int)
    pagination = (
        Notification.query.filter_by(user_id=current_user.id)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .paginate(page=page, per_page=current_app.config["ITEMS_PER_PAGE"] * 2, error_out=False)
    )
    return render_template("notifications/list.html", pagination=pagination)


@bp.route("/read-all", methods=["POST"])
@login_required
def read_all():
    Notification.query.filter_by(user_id=current_user.id, is_read=False).update({"is_read": True})
    db.session.commit()
    return redirect(url_for("notifications.index"))


@bp.route("/<int:notification_id>/read", methods=["POST"])
@login_required
def read(notification_id):
    item = db.get_or_404(Notification, notification_id)
    if item.user_id != current_user.id:  # อ่านได้เฉพาะแจ้งเตือนของตนเอง
        from flask import abort
        abort(403)
    item.is_read = True
    db.session.commit()
    return redirect(safe_next_url(item.link) or url_for("notifications.index"))
