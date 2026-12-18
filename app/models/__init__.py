"""นำเข้าโมเดลทั้งหมดเพื่อให้ SQLAlchemy / Migration รู้จักทุกตาราง"""
from .activity import ActivityLog
from .book import Book, BookCopy
from .borrowing import Borrowing, BorrowingDetail
from .category import Category
from .fine import Fine, Payment
from .member import Member
from .notification import Notification
from .reservation import Reservation
from .setting import SystemSetting
from .user import User

__all__ = [
    "ActivityLog", "Book", "BookCopy", "Borrowing", "BorrowingDetail", "Category",
    "Fine", "Payment", "Member", "Notification", "Reservation", "SystemSetting", "User",
]
