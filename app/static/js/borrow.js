// หน้าบันทึกการยืม: ค้นหาสมาชิก/เล่มหนังสือ และเพิ่ม-ลบแถวรหัสเล่ม
(() => {
    const memberInput = document.getElementById('member_code');
    const memberBox = document.getElementById('member-suggest');
    const info = document.getElementById('member-info');
    const list = document.getElementById('copy-list');
    const copyBox = document.getElementById('copy-suggest');
    let timer, activeInput = null;

    const debounce = fn => (...a) => { clearTimeout(timer); timer = setTimeout(() => fn(...a), 250); };
    const esc = s => String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
    const typeNames = {student: 'นักเรียน/นักศึกษา', teacher: 'อาจารย์', staff: 'บุคลากร'};

    function showInfo(m) {
        const warn = [];
        if (m.status !== 'active') warn.push('สมาชิกถูกระงับ');
        if (m.owed > 0) warn.push('ค่าปรับค้าง ' + m.owed.toFixed(2) + ' บาท');
        if (m.overdue > 0) warn.push('มีเล่มเกินกำหนด ' + m.overdue + ' เล่ม');
        info.innerHTML = `<span class="text-secondary">${esc(m.name)} (${typeNames[m.type] || ''}) · ยืมอยู่ ${m.active}/${m.max} เล่ม</span>` +
            (warn.length ? `<div class="text-danger">${esc(warn.join(' · '))}</div>` : '');
    }

    async function searchMembers() {
        const q = memberInput.value.trim();
        if (!q) { memberBox.classList.add('d-none'); info.textContent = ''; return; }
        const res = await fetch(memberInput.dataset.memberUrl + '?q=' + encodeURIComponent(q));
        const items = res.ok ? await res.json() : [];
        memberBox.innerHTML = '';
        items.forEach(m => {
            const b = document.createElement('button');
            b.type = 'button'; b.className = 'list-group-item list-group-item-action';
            b.textContent = `${m.code} - ${m.name}`;
            b.addEventListener('click', () => { memberInput.value = m.code; memberBox.classList.add('d-none'); showInfo(m); });
            memberBox.appendChild(b);
        });
        memberBox.classList.toggle('d-none', !items.length);
        const exact = items.find(m => m.code.toLowerCase() === q.toLowerCase());
        if (exact) showInfo(exact);
    }
    memberInput.addEventListener('input', debounce(searchMembers));
    if (memberInput.value) searchMembers();

    async function searchCopies(input) {
        activeInput = input;
        const q = input.value.trim();
        if (q.length < 2) { copyBox.classList.add('d-none'); return; }
        const res = await fetch(list.dataset.copyUrl + '?q=' + encodeURIComponent(q));
        const items = res.ok ? await res.json() : [];
        copyBox.innerHTML = '';
        items.forEach(c => {
            const b = document.createElement('button');
            b.type = 'button'; b.className = 'list-group-item list-group-item-action';
            b.textContent = `${c.code} - ${c.title}`;
            b.addEventListener('click', () => { activeInput.value = c.code; copyBox.classList.add('d-none'); });
            copyBox.appendChild(b);
        });
        input.closest('.copy-row').after(copyBox);
        copyBox.classList.toggle('d-none', !items.length);
    }
    list.addEventListener('input', debounce(e => { if (e.target.classList.contains('copy-input')) searchCopies(e.target); }));

    list.addEventListener('click', e => {
        if (!e.target.classList.contains('remove-copy')) return;
        const rows = list.querySelectorAll('.copy-row');
        if (rows.length > 1) e.target.closest('.copy-row').remove();
        else rows[0].querySelector('input').value = '';
    });
    document.getElementById('add-copy').addEventListener('click', () => {
        const row = list.querySelector('.copy-row').cloneNode(true);
        row.querySelector('input').value = '';
        list.appendChild(row);
        row.querySelector('input').focus();
    });
    // กด Enter ในช่องรหัสเล่ม = เพิ่มแถวถัดไป (ไม่ส่งฟอร์มโดยไม่ตั้งใจ)
    list.addEventListener('keydown', e => {
        if (e.key === 'Enter' && e.target.classList.contains('copy-input')) {
            e.preventDefault();
            document.getElementById('add-copy').click();
        }
    });
    document.addEventListener('click', e => {
        if (!memberBox.contains(e.target) && e.target !== memberInput) memberBox.classList.add('d-none');
        if (!copyBox.contains(e.target) && !e.target.classList.contains('copy-input')) copyBox.classList.add('d-none');
    });
})();
