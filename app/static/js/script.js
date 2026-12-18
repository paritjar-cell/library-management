// สคริปต์กลางของระบบ: Toast, เมนูมือถือ, กล่องยืนยัน, สถานะกำลังโหลด
document.addEventListener('DOMContentLoaded', () => {

    // แสดง Toast ที่ถูกสร้างจาก flash message
    document.querySelectorAll('.toast').forEach(el => new bootstrap.Toast(el).show());

    // เมนู Sidebar บนมือถือ
    const sidebar = document.getElementById('sidebar');
    const backdrop = document.getElementById('sidebar-backdrop');
    const toggle = document.getElementById('sidebar-toggle');
    const setMenu = open => {
        if (!sidebar) return;
        sidebar.classList.toggle('open', open);
        backdrop.classList.toggle('show', open);
    };
    if (toggle) toggle.addEventListener('click', () => setMenu(!sidebar.classList.contains('open')));
    if (backdrop) backdrop.addEventListener('click', () => setMenu(false));

    // กล่องยืนยันก่อนทำรายการสำคัญ (ฟอร์มที่มี data-confirm หรือปุ่มที่มี data-confirm-btn)
    const modalEl = document.getElementById('confirm-modal');
    const modal = modalEl ? new bootstrap.Modal(modalEl) : null;
    let pending = null;
    if (modal) {
        document.getElementById('confirm-ok').addEventListener('click', () => {
            const submit = pending; pending = null; modal.hide();
            if (submit) submit();
        });
        document.addEventListener('submit', e => {
            const form = e.target;
            const btn = e.submitter;
            const message = (btn && btn.dataset.confirmBtn) || form.dataset.confirm;
            if (!message || form.dataset.confirmed) return;
            e.preventDefault();
            document.getElementById('confirm-message').textContent = message;
            pending = () => {
                form.dataset.confirmed = '1';
                form.requestSubmit ? form.requestSubmit(btn || undefined) : form.submit();
            };
            modal.show();
        }, true);
    }

    // สถานะกำลังโหลด และป้องกันการกดส่งซ้ำ
    document.addEventListener('submit', e => {
        if (e.defaultPrevented) return;
        const btn = e.submitter || e.target.querySelector('button[type=submit], button:not([type])');
        if (btn) setTimeout(() => { btn.classList.add('is-loading'); }, 0);
    });
});
