from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy.types import Integer, TypeDecorator


class Money(TypeDecorator):
    """เก็บจำนวนเงินเป็นสตางค์ (Integer) เพื่อความแม่นยำ ไม่ใช้ Float
    ฝั่ง Python ทำงานกับ Decimal"""
    impl = Integer
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return int((Decimal(str(value)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return (Decimal(value) / 100).quantize(Decimal("0.01"))
