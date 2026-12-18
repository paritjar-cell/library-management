from functools import wraps

from flask import abort, current_app
from flask_login import current_user

from ..constants import ROLE_ADMIN, STAFF_ROLES


def roles_required(*roles):
    """จำกัดสิทธิ์ตาม Role (ไม่ล็อกอิน -> ไปหน้า Login, ไม่มีสิทธิ์ -> 403)"""
    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if not current_user.is_authenticated:
                return current_app.login_manager.unauthorized()
            if current_user.role not in roles:
                abort(403)
            return view(*args, **kwargs)
        return wrapper
    return decorator


staff_required = roles_required(*STAFF_ROLES)
admin_required = roles_required(ROLE_ADMIN)
