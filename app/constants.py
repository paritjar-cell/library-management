"""ค่าคงที่และป้ายชื่อ (Label) ที่ใช้ร่วมกันทั้งระบบ"""

ROLE_ADMIN = "admin"
ROLE_LIBRARIAN = "librarian"
ROLE_MEMBER = "member"
STAFF_ROLES = (ROLE_ADMIN, ROLE_LIBRARIAN)

# รูปแบบ: ค่าในฐานข้อมูล -> (ข้อความภาษาไทย, สีของ Bootstrap Badge)
LABELS = {
    "role": {
        "admin": ("ผู้ดูแลระบบ", "danger"),
        "librarian": ("เจ้าหน้าที่ห้องสมุด", "primary"),
        "member": ("สมาชิก", "secondary"),
    },
    "member_type": {
        "student": ("นักเรียน/นักศึกษา", "info"),
        "teacher": ("อาจารย์", "primary"),
        "staff": ("บุคลากร", "secondary"),
    },
    "member_status": {
        "active": ("ใช้งาน", "success"),
        "suspended": ("ระงับ", "danger"),
    },
    "copy": {
        "available": ("พร้อมให้ยืม", "success"),
        "borrowed": ("ถูกยืม", "primary"),
        "reserved": ("ถูกจอง", "warning"),
        "maintenance": ("ซ่อมบำรุง", "secondary"),
        "lost": ("สูญหาย", "danger"),
    },
    "borrowing": {
        "active": ("กำลังยืม", "primary"),
        "returned": ("คืนครบแล้ว", "success"),
        "cancelled": ("ยกเลิก", "secondary"),
    },
    "detail": {
        "borrowed": ("ยืมอยู่", "primary"),
        "returned": ("คืนแล้ว", "success"),
        "lost": ("สูญหาย", "danger"),
        "cancelled": ("ยกเลิก", "secondary"),
    },
    "fine": {
        "unpaid": ("ค้างชำระ", "danger"),
        "partial": ("ชำระบางส่วน", "warning"),
        "paid": ("ชำระแล้ว", "success"),
        "waived": ("ยกเว้น", "secondary"),
    },
    "fine_type": {
        "overdue": ("คืนเกินกำหนด", "warning"),
        "lost": ("หนังสือสูญหาย", "danger"),
    },
    "reservation": {
        "waiting": ("รอคิว", "info"),
        "ready": ("พร้อมรับ", "success"),
        "fulfilled": ("รับแล้ว", "secondary"),
        "cancelled": ("ยกเลิก", "secondary"),
        "expired": ("หมดเวลารับ", "warning"),
    },
    "payment_method": {
        "cash": ("เงินสด", "secondary"),
        "transfer": ("โอนเงิน", "secondary"),
        "other": ("อื่น ๆ", "secondary"),
    },
}

MEMBER_TYPES = [(k, v[0]) for k, v in LABELS["member_type"].items()]
ROLES = [(k, v[0]) for k, v in LABELS["role"].items()]
# สถานะที่เจ้าหน้าที่ตั้งเองได้ (borrowed/reserved ระบบเป็นผู้กำหนด)
MANUAL_COPY_STATUSES = ("available", "maintenance", "lost")
