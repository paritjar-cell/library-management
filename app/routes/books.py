import re
from decimal import Decimal

from flask import (
    Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import func, or_
from sqlalchemy.orm import joinedload, selectinload

from ..constants import MANUAL_COPY_STATUSES
from ..extensions import db
from ..forms import BookForm, CategoryForm, clean_str, normalize_isbn
from ..models import Book, BookCopy, Borrowing, BorrowingDetail, Category, Reservation
from ..services.notifications import flash_success
from ..services.reservations import release_copy
from ..utils.decorators import staff_required
from ..utils.helpers import delete_upload, like_pattern, log_activity, save_image

bp = Blueprint("books", __name__, url_prefix="/books")

ACTIVE_RES = ("waiting", "ready")


def next_copy_codes(book, count):
    """สร้างรหัสเล่มรูปแบบ B00012-03 ต่อจากเลขสูงสุดที่มีอยู่"""
    highest = 0
    for copy in book.copies:
        match = re.search(r"-(\d+)$", copy.copy_code)
        if match:
            highest = max(highest, int(match.group(1)))
    return [f"B{book.id:05d}-{highest + i:02d}" for i in range(1, count + 1)]


def add_copies(book, count):
    for code in next_copy_codes(book, count):
        book.copies.append(BookCopy(copy_code=code, status="available"))
    db.session.flush()


@bp.route("/")
@login_required
def index():
    q = request.args.get("q", "").strip()
    category = request.args.get("category", type=int)
    availability = request.args.get("availability", "")
    page = request.args.get("page", 1, type=int)

    query = Book.query.options(selectinload(Book.copies), joinedload(Book.category))
    if q:
        like = like_pattern(q)
        isbn_like = like_pattern(normalize_isbn(q)) if normalize_isbn(q) else like
        query = query.filter(or_(
            Book.title.ilike(like, escape="\\"), Book.author.ilike(like, escape="\\"),
            Book.isbn.ilike(isbn_like, escape="\\"),
        ))
    if category:
        query = query.filter(Book.category_id == category)
    if availability == "available":
        query = query.filter(Book.copies.any(BookCopy.status == "available"))
    elif availability == "unavailable":
        query = query.filter(~Book.copies.any(BookCopy.status == "available"))
    pagination = query.order_by(Book.title).paginate(
        page=page, per_page=current_app.config["ITEMS_PER_PAGE"], error_out=False
    )
    categories = Category.query.order_by(Category.name).all()
    return render_template(
        "books/list.html", pagination=pagination, categories=categories,
        q=q, category=category, availability=availability,
    )


def _apply_cover(form, book):
    """จัดการอัปโหลด/ลบรูปปก คืนข้อความผิดพลาดหรือ None"""
    new_file = form.cover.data
    if new_file and getattr(new_file, "filename", ""):
        try:
            filename = save_image(new_file, "covers")
        except ValueError as exc:
            return str(exc)
        delete_upload("covers", book.cover_image)
        book.cover_image = filename
    elif form.remove_cover.data and book.cover_image:
        delete_upload("covers", book.cover_image)
        book.cover_image = None
    return None


def _fill_book(form, book):
    book.title = form.title.data.strip()
    book.isbn = normalize_isbn(form.isbn.data) or None
    book.author = form.author.data.strip()
    book.publisher = clean_str(form.publisher.data)
    book.publish_year = form.publish_year.data
    book.category_id = form.category_id.data or None
    book.description = clean_str(form.description.data)
    book.price = form.price.data if form.price.data is not None else Decimal("0.00")


@bp.route("/new", methods=["GET", "POST"])
@staff_required
def create():
    form = BookForm()
    if form.validate_on_submit():
        book = Book()
        _fill_book(form, book)
        error = _apply_cover(form, book)
        if error:
            form.cover.errors.append(error)
        else:
            db.session.add(book)
            db.session.flush()
            add_copies(book, form.initial_copies.data or 0)
            log_activity("create_book", f"เพิ่มหนังสือ: {book.title}")
            db.session.commit()
            flash_success(f"เพิ่มหนังสือ “{book.title}” เรียบร้อยแล้ว")
            return redirect(url_for("books.detail", book_id=book.id))
    return render_template("books/form.html", form=form, book=None)


@bp.route("/<int:book_id>/edit", methods=["GET", "POST"])
@staff_required
def edit(book_id):
    book = db.get_or_404(Book, book_id)
    form = BookForm(obj=book, book=book)
    if request.method == "GET":
        form.category_id.data = book.category_id or 0
    if form.validate_on_submit():
        _fill_book(form, book)
        error = _apply_cover(form, book)
        if error:
            form.cover.errors.append(error)
        else:
            log_activity("update_book", f"แก้ไขหนังสือ: {book.title}")
            db.session.commit()
            flash_success(f"บันทึกการแก้ไข “{book.title}” เรียบร้อยแล้ว")
            return redirect(url_for("books.detail", book_id=book.id))
    return render_template("books/form.html", form=form, book=book)


@bp.route("/<int:book_id>")
@login_required
def detail(book_id):
    book = db.get_or_404(Book, book_id)
    reservations, history = [], []
    if current_user.is_staff:
        reservations = (
            Reservation.query.filter(Reservation.book_id == book.id, Reservation.status.in_(ACTIVE_RES))
            .order_by(Reservation.created_at, Reservation.id).all()
        )
        history = (
            BorrowingDetail.query.join(BookCopy, BorrowingDetail.copy_id == BookCopy.id)
            .join(Borrowing, BorrowingDetail.borrowing_id == Borrowing.id)
            .filter(BookCopy.book_id == book.id)
            .order_by(Borrowing.borrowed_at.desc()).limit(15).all()
        )
    my_reservation = None
    if current_user.member_id:
        my_reservation = Reservation.query.filter(
            Reservation.book_id == book.id, Reservation.member_id == current_user.member_id,
            Reservation.status.in_(ACTIVE_RES),
        ).first()
    return render_template(
        "books/detail.html", book=book, reservations=reservations, history=history,
        my_reservation=my_reservation, manual_statuses=MANUAL_COPY_STATUSES,
    )


@bp.route("/<int:book_id>/delete", methods=["POST"])
@staff_required
def delete(book_id):
    book = db.get_or_404(Book, book_id)
    has_history = (
        db.session.query(BorrowingDetail.id).join(BookCopy, BorrowingDetail.copy_id == BookCopy.id)
        .filter(BookCopy.book_id == book.id).first()
    )
    has_active_res = Reservation.query.filter(
        Reservation.book_id == book.id, Reservation.status.in_(ACTIVE_RES)
    ).first()
    if has_history or has_active_res:
        flash("ไม่สามารถลบได้ เพราะมีประวัติการยืมหรือการจองที่เกี่ยวข้อง "
              "(ให้ตั้งสถานะเล่มเป็น สูญหาย/ซ่อมบำรุง แทน)", "danger")
        return redirect(url_for("books.detail", book_id=book.id))
    title = book.title
    delete_upload("covers", book.cover_image)
    db.session.delete(book)
    log_activity("delete_book", f"ลบหนังสือ: {title}")
    db.session.commit()
    flash_success(f"ลบหนังสือ “{title}” เรียบร้อยแล้ว")
    return redirect(url_for("books.index"))


# ---------- เล่มหนังสือ (Copies) ----------
@bp.route("/<int:book_id>/copies", methods=["POST"])
@staff_required
def add_copy(book_id):
    book = db.get_or_404(Book, book_id)
    count = request.form.get("count", 1, type=int)
    if not 1 <= count <= 100:
        flash("จำนวนเล่มต้องอยู่ระหว่าง 1-100", "danger")
        return redirect(url_for("books.detail", book_id=book.id))
    add_copies(book, count)
    # ถ้ามีคิวจองอยู่ เล่มใหม่ต้องถูกส่งให้ผู้จองก่อน
    for copy in [c for c in book.copies if c.status == "available"]:
        release_copy(copy)
    log_activity("add_copies", f"เพิ่ม {count} เล่ม: {book.title}")
    db.session.commit()
    flash_success(f"เพิ่มหนังสือ {count} เล่มเรียบร้อยแล้ว")
    return redirect(url_for("books.detail", book_id=book.id))


@bp.route("/copies/<int:copy_id>/status", methods=["POST"])
@staff_required
def copy_status(copy_id):
    copy = db.get_or_404(BookCopy, copy_id)
    status = request.form.get("status")
    if status not in MANUAL_COPY_STATUSES:
        abort(400)
    if copy.status in ("borrowed", "reserved"):
        flash("ไม่สามารถเปลี่ยนสถานะเล่มที่ถูกยืมหรือถูกจองอยู่ได้", "danger")
    else:
        if status == "available":
            release_copy(copy)  # ถ้ามีคิวจอง จะกลายเป็น reserved
        else:
            copy.status = status
        log_activity("copy_status", f"เล่ม {copy.copy_code} -> {status}")
        db.session.commit()
        flash_success(f"อัปเดตสถานะเล่ม {copy.copy_code} เรียบร้อยแล้ว")
    return redirect(url_for("books.detail", book_id=copy.book_id))


@bp.route("/copies/<int:copy_id>/delete", methods=["POST"])
@staff_required
def delete_copy(copy_id):
    copy = db.get_or_404(BookCopy, copy_id)
    book_id = copy.book_id
    if copy.details or copy.status in ("borrowed", "reserved"):
        flash("ไม่สามารถลบเล่มที่มีประวัติการยืมหรือกำลังถูกใช้งานได้", "danger")
    else:
        code = copy.copy_code
        db.session.delete(copy)
        log_activity("delete_copy", f"ลบเล่ม {code}")
        db.session.commit()
        flash_success(f"ลบเล่ม {code} เรียบร้อยแล้ว")
    return redirect(url_for("books.detail", book_id=book_id))


@bp.route("/copies/search")
@staff_required
def copy_search():
    """ค้นหารหัสเล่มที่พร้อมยืม (ใช้เติมข้อความอัตโนมัติในหน้าบันทึกการยืม)"""
    q = request.args.get("q", "").strip()
    if len(q) < 2:
        return jsonify([])
    like = like_pattern(q)
    rows = (
        db.session.query(BookCopy.copy_code, Book.title)
        .join(Book, Book.id == BookCopy.book_id)
        .filter(BookCopy.status == "available",
                or_(BookCopy.copy_code.ilike(like, escape="\\"), Book.title.ilike(like, escape="\\")))
        .order_by(BookCopy.copy_code).limit(10).all()
    )
    return jsonify([{"code": code, "title": title} for code, title in rows])


# ---------- หมวดหมู่ ----------
@bp.route("/categories", methods=["GET", "POST"])
@staff_required
def categories():
    form = CategoryForm()
    if form.validate_on_submit():
        name = form.name.data.strip()
        if Category.query.filter(func.lower(Category.name) == name.lower()).first():
            flash("มีหมวดหมู่นี้อยู่แล้ว", "danger")
        else:
            db.session.add(Category(name=name, description=clean_str(form.description.data)))
            log_activity("create_category", f"เพิ่มหมวดหมู่: {name}")
            db.session.commit()
            flash_success(f"เพิ่มหมวดหมู่ “{name}” เรียบร้อยแล้ว")
            return redirect(url_for("books.categories"))
    elif request.method == "POST":
        flash("ข้อมูลหมวดหมู่ไม่ถูกต้อง", "danger")
    rows = (
        db.session.query(Category, func.count(Book.id))
        .outerjoin(Book, Book.category_id == Category.id)
        .group_by(Category.id).order_by(Category.name).all()
    )
    return render_template("books/categories.html", rows=rows, form=form)


@bp.route("/categories/<int:category_id>/edit", methods=["POST"])
@staff_required
def edit_category(category_id):
    category = db.get_or_404(Category, category_id)
    form = CategoryForm()
    if form.validate_on_submit():
        name = form.name.data.strip()
        clash = Category.query.filter(func.lower(Category.name) == name.lower(), Category.id != category.id).first()
        if clash:
            flash("มีหมวดหมู่ชื่อนี้อยู่แล้ว", "danger")
        else:
            category.name = name
            category.description = clean_str(form.description.data)
            log_activity("update_category", f"แก้ไขหมวดหมู่: {name}")
            db.session.commit()
            flash_success("บันทึกหมวดหมู่เรียบร้อยแล้ว")
    else:
        flash("ข้อมูลหมวดหมู่ไม่ถูกต้อง", "danger")
    return redirect(url_for("books.categories"))


@bp.route("/categories/<int:category_id>/delete", methods=["POST"])
@staff_required
def delete_category(category_id):
    category = db.get_or_404(Category, category_id)
    if category.books:
        flash("ไม่สามารถลบหมวดหมู่ที่ยังมีหนังสืออยู่ได้", "danger")
    else:
        name = category.name
        db.session.delete(category)
        log_activity("delete_category", f"ลบหมวดหมู่: {name}")
        db.session.commit()
        flash_success(f"ลบหมวดหมู่ “{name}” เรียบร้อยแล้ว")
    return redirect(url_for("books.categories"))
