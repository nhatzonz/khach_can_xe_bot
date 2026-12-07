'use strict';
/* Giao diện "Khách cần xe": chỉ hiển thị. Mọi việc thật do Python làm (window.pywebview.api). */

const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const api = () => window.pywebview.api;
const icon = (id, cls = 's16') => `<svg class="i ${cls}" aria-hidden="true"><use href="#i-${id}"/></svg>`;
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const dong = (s) => String(s || '').split('\n').map((x) => x.trim()).filter(Boolean);

const TRANG = {
  tong_quan: ['Tổng quan', 'Theo dõi việc quét các nhóm Facebook và khách cần xe mới'],
  nick: ['Nick & nhóm', 'Mỗi nick Facebook quét một danh sách nhóm riêng, các nick chạy cùng lúc'],
  tu_khoa: ['Từ khoá', 'Bài có từ khoá cần xe được giữ lại; bài dính từ loại trừ (nhà xe quảng cáo) bị bỏ qua'],
  telegram: ['Telegram', 'Bot báo khách mới, nhận lệnh và chia khách theo tuyến cho từng nhóm'],
  cai_dat: ['Cài đặt', 'Nhịp quét, nghỉ đêm, file Excel và chạy 24/7'],
};
const TEN_TT = { dang_quet: 'Đang quét', cho: 'Chờ lượt sau', nghi_dem: 'Nghỉ đêm', nghi: 'Đang dừng', dang_nhap: 'Đang đăng nhập' };
// [nền avatar, chữ avatar, nền nhãn trong nhật ký, chữ nhãn trong nhật ký]
const MAU_NICK = [
  ['#EAF4FF', '#2F6FC4', 'rgba(76,159,255,.16)', '#8EC2FF'],
  ['#F3EEFF', '#6D4BC4', 'rgba(160,124,255,.18)', '#C3ADFF'],
  ['#E8F7EE', '#1F7A45', 'rgba(52,199,120,.16)', '#7EDDA6'],
  ['#FFF1E6', '#B4530F', 'rgba(255,152,64,.16)', '#FFB880'],
  ['#FDECF5', '#B0306F', 'rgba(240,98,166,.16)', '#F59AC6'],
  ['#E6F7F7', '#137272', 'rgba(45,190,190,.16)', '#7FDADA'],
];
const NHAN_NICK = {
  da_dang_nhap: ['luc', 'Đã đăng nhập'], chua_dang_nhap: ['xam', 'Chưa đăng nhập'],
  can_xu_ly: ['vang', 'Cần xác minh'], dang_dang_nhap: ['xanh', 'Đang đăng nhập'],
};

const S = {
  cd: null, nhomNick: {}, nickChon: '', nhomPhu: [], nickServer: [], tinh: [],
  trang: 'tong_quan', sua: false, sauLog: 0, sauTb: 0, t: null, veNick: '', hopMo: false,
};

/* ---------------- Tiện ích ---------------- */
function mauNick(ten) {
  const ds = S.nickServer.map((n) => n.ten);
  let i = ds.indexOf(ten);
  if (i < 0) i = [...ten].reduce((a, c) => a + c.charCodeAt(0), 0);
  return MAU_NICK[i % MAU_NICK.length];
}
function avatar(ten, lon = false) {
  const m = mauNick(ten);
  return `<span class="av${lon ? ' lon' : ''}" style="background:${m[0]};color:${m[1]}">${esc((ten[0] || '?').toUpperCase())}</span>`;
}
function dongHo(giay) {
  const h = Math.floor(giay / 3600), m = Math.floor((giay % 3600) / 60), s = giay % 60;
  return h ? `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}` : `${m}:${String(s).padStart(2, '0')}`;
}

/* ---------------- Thông báo nổi & hộp thoại ---------------- */
function toast(loai, tieuDe, noiDung = '', ms = 5000) {
  const ic = { thanh_cong: 'check', loi: 'x-circle', canh_bao: 'alert', thong_tin: 'info' }[loai] || 'info';
  const el = document.createElement('div');
  el.className = `toast ${loai}`;
  el.setAttribute('role', loai === 'loi' ? 'alert' : 'status');
  el.innerHTML = `<span class="ti">${icon(ic)}</span><div class="tn"><div class="tt">${esc(tieuDe)}</div>${noiDung ? `<div class="tc">${esc(noiDung)}</div>` : ''}</div>
    <button class="icon-btn" aria-label="Đóng" style="width:28px;height:28px">${icon('x-circle', 's14')}</button>`;
  el.querySelector('button').onclick = () => el.remove();
  $('#toasts').prepend(el);
  if (ms) setTimeout(() => el.remove(), loai === 'loi' ? ms * 2 : ms);
}

function hop({ tieuDe, moTa = '', than = '', nut = [], rong = false, khiMo = null }) {
  return new Promise((xong) => {
    const man = document.createElement('div');
    man.className = 'man';
    man.innerHTML = `<div class="hop${rong ? ' rong' : ''}" role="dialog" aria-modal="true" aria-labelledby="hop-td">
      <div class="hop-dau"><h3 id="hop-td">${esc(tieuDe)}</h3>${moTa ? `<p>${esc(moTa)}</p>` : ''}</div>
      ${than ? `<div class="hop-than">${than}</div>` : '<div style="height:20px"></div>'}
      <div class="hop-chan"></div></div>`;
    const chan = man.querySelector('.hop-chan');
    const dong_ = (v) => { man.remove(); S.hopMo = false; document.removeEventListener('keydown', phim); xong(v); };
    nut.forEach((n) => {
      const b = document.createElement('button');
      b.className = 'btn' + (n.loai ? ' ' + n.loai : '');
      b.textContent = n.chu;
      b.onclick = async () => {
        if (n.kiem) { const v = await n.kiem(man); if (v === false) return; dong_(v); return; }
        dong_(n.giaTri);
      };
      chan.appendChild(b);
    });
    const phim = (e) => {
      if (e.key === 'Escape') dong_(null);
      if (e.key === 'Enter' && e.target.tagName === 'INPUT') { const b = chan.querySelector('.chinh-nut, .nguy'); if (b) b.click(); }
    };
    document.addEventListener('keydown', phim);
    man.addEventListener('mousedown', (e) => { if (e.target === man) dong_(null); });
    document.body.appendChild(man);
    S.hopMo = true;
    if (khiMo) khiMo(man);
    const dau = man.querySelector('input, textarea') || chan.lastElementChild;
    if (dau) dau.focus();
  });
}
const xacNhan = (tieuDe, moTa, chuOk = 'Đồng ý', nguy = false) =>
  hop({ tieuDe, moTa, nut: [{ chu: 'Huỷ', giaTri: false }, { chu: chuOk, loai: nguy ? 'nguy' : 'chinh-nut', giaTri: true }] });
const nhapChu = (tieuDe, moTa, nhan, goiY = '') =>
  hop({
    tieuDe, moTa,
    than: `<div class="truong"><label for="hop-o">${esc(nhan)}</label><input id="hop-o" class="o" placeholder="${esc(goiY)}" spellcheck="false"></div>`,
    nut: [{ chu: 'Huỷ', giaTri: null }, { chu: 'Tiếp tục', loai: 'chinh-nut', kiem: (m) => m.querySelector('#hop-o').value.trim() || false }],
  });

/* ---------------- Chuyển trang ---------------- */
function chuyenTrang(ma) {
  S.trang = ma;
  $$('.menu button').forEach((b) => { b.classList.toggle('on', b.dataset.trang === ma); b.setAttribute('aria-current', b.dataset.trang === ma ? 'page' : 'false'); });
  $$('section.trang').forEach((s) => s.classList.toggle('an', s.dataset.trang !== ma));
  $('#tieu-de').textContent = TRANG[ma][0];
  $('#mo-ta').textContent = TRANG[ma][1];
  $('#nut-luu').classList.toggle('an', ma === 'tong_quan');
  $('#vung-cuon').scrollTop = 0;
  if (ma === 'tong_quan') cuonLogXuong();
}

/* ---------------- Cài đặt: nạp, gom, lưu ---------------- */
const O_SO = { 'tg-chu-ky': 'telegram_chu_ky_file_phut', 'cd-chu-ky': 'chu_ky_phut', 'cd-nghi': 'nghi_giua_nhom_giay',
  'cd-cuon': 'cuon_toi_da', 'cd-lui': 'lui_toi_da_gio', 'cd-dem-tu': 'nghi_dem_tu', 'cd-dem-den': 'nghi_dem_den' };
const O_CHU = { 'tg-token': 'telegram_token', 'tg-chat': 'telegram_chat_id', 'tg-quyen': 'telegram_nguoi_ra_lenh', 'cd-excel': 'file_excel' };
const O_TICH = { 'tg-bat': 'telegram_bat', 'tg-tung-bai': 'telegram_tin_tung_bai', 'tg-file': 'telegram_gui_file',
  'cd-dem': 'nghi_dem_bat', 'cd-xem-lai': 'luu_bai_xem_lai', 'cd-an': 'an_trinh_duyet' };

function napCaiDat(cd) {
  S.cd = cd;
  S.tinh = cd.tat_ca_tinh || [];
  S.nhomNick = JSON.parse(JSON.stringify(cd.nhom_theo_nick || {}));
  S.nhomPhu = JSON.parse(JSON.stringify(cd.telegram_nhom_phu || []));
  for (const [id, k] of Object.entries({ ...O_SO, ...O_CHU })) $('#' + id).value = cd[k] ?? '';
  for (const [id, k] of Object.entries(O_TICH)) $('#' + id).checked = !!cd[k];
  $('#cd-tu-mo').checked = !!cd.tu_khoi_dong;
  $('#cd-tu-quet').checked = !!cd.tu_quet_khi_mo;
  $('#o-can').value = (cd.tu_khoa_can || []).join('\n');
  $('#o-loai').value = (cd.tu_khoa_loai || []).join('\n');
  demTuKhoa();
  chonNick(cd.tai_khoan || Object.keys(S.nhomNick)[0] || '');
  veNhomPhu();
}

function thuThap() {
  if (S.nickChon) S.nhomNick[S.nickChon] = dong($('#o-nhom').value);
  const d = { tai_khoan: S.nickChon, nhom_theo_nick: S.nhomNick, telegram_nhom_phu: S.nhomPhu,
    tu_khoa_can: dong($('#o-can').value), tu_khoa_loai: dong($('#o-loai').value),
    tu_khoi_dong: $('#cd-tu-mo').checked, tu_quet_khi_mo: $('#cd-tu-quet').checked };
  for (const [id, k] of Object.entries({ ...O_SO, ...O_CHU })) d[k] = $('#' + id).value.trim();
  for (const [id, k] of Object.entries(O_TICH)) d[k] = $('#' + id).checked;
  return d;
}

let henNhap = null;
function daSua() {
  S.sua = true;
  $('#chua-luu').classList.remove('an');
  $('#da-luu').classList.remove('hien');
  clearTimeout(henNhap);
  henNhap = setTimeout(() => api().nhap(thuThap()), 400);   // tắt tool khi chưa bấm Lưu vẫn giữ được
}

async function luu(imLang = false) {
  const r = await api().luu(thuThap());
  if (!r.ok) { toast('loi', 'Chưa lưu được', r.loi); return false; }
  S.sua = false;
  $('#chua-luu').classList.add('an');
  if (!imLang) {
    const el = $('#da-luu');
    el.classList.add('hien');
    clearTimeout(el._hen);
    el._hen = setTimeout(() => el.classList.remove('hien'), 2500);
  }
  veNick();
  return true;
}

/* ---------------- Nick & nhóm ---------------- */
function tatCaNick() {
  return [...new Set([...S.nickServer.map((n) => n.ten), ...Object.keys(S.nhomNick)])];
}
function chonNick(ten) {
  if (S.nickChon) S.nhomNick[S.nickChon] = dong($('#o-nhom').value);
  S.nickChon = ten;
  $('#o-nhom').value = (S.nhomNick[ten] || []).join('\n');
  $('#o-nhom').disabled = !ten;
  S.veNick = '';
  veNick();
}
function veNick() {
  const ten = S.nickChon;
  const soNhom = (n) => (n === ten ? dong($('#o-nhom').value) : (S.nhomNick[n] || [])).length;
  const ds = tatCaNick();
  const khoa = JSON.stringify([ten, ds.map((n) => [n, soNhom(n), (S.nickServer.find((x) => x.ten === n) || {}).trang_thai])]);
  $('#tieu-de-nhom').textContent = ten ? `Nhóm của ${ten}` : 'Chưa có nick nào';
  $('#dem-nhom').textContent = `${soNhom(ten)} nhóm`;
  const giao = ds.filter((n) => soNhom(n));
  $('#dang-giao').innerHTML = giao.length
    ? `<span>Đang giao:</span>${giao.map((n) => `<span class="pill vien">${esc(n)} · ${soNhom(n)}</span>`).join('')}<span>= ${giao.reduce((a, n) => a + soNhom(n), 0)} nhóm</span>`
    : '<span>Chưa giao nhóm nào cho nick nào.</span>';
  if (khoa === S.veNick) return;
  S.veNick = khoa;
  $('#ds-nick').innerHTML = ds.length ? ds.map((n) => {
    const sv = S.nickServer.find((x) => x.ten === n) || {};
    const [mau, chu] = NHAN_NICK[sv.trang_thai] || NHAN_NICK.chua_dang_nhap;
    return `<button class="the-nick${n === ten ? ' on' : ''}" data-nick="${esc(n)}" ${sv.loi ? `title="${esc(sv.loi)}"` : ''}>
      ${avatar(n, true)}<span class="giua"><span class="ten">${esc(n)}</span>
      <span class="phu" style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">${soNhom(n)} nhóm<span class="pill ${mau}" style="font-size:12px;padding:0 8px">${chu}</span></span></span></button>`;
  }).join('') : '<div class="goi-y">Chưa có nick nào. Bấm “Thêm nick” để đăng nhập Facebook.</div>';
  $$('#ds-nick .the-nick').forEach((b) => (b.onclick = () => chonNick(b.dataset.nick)));
}

/* ---------------- Từ khoá ---------------- */
function demTuKhoa() {
  $('#dem-can').textContent = `${dong($('#o-can').value).length} cụm`;
  $('#dem-loai').textContent = `${dong($('#o-loai').value).length} cụm`;
}

/* ---------------- Nhóm phụ theo tuyến ---------------- */
function veNhomPhu() {
  const tb = $('#bang-nhom-phu');
  if (!S.nhomPhu.length) {
    tb.innerHTML = '<tr><td colspan="5" class="trong">Chưa có nhóm phụ nào. Bấm “Thêm nhóm” để chia khách theo tuyến.</td></tr>';
    return;
  }
  tb.innerHTML = S.nhomPhu.map((n, i) => {
    const bat = n.bat !== false;
    const soQuyen = (String(n.nguoi_ra_lenh || '').match(/\d+/g) || []).length;
    return `<tr class="${bat ? '' : 'tat'}">
      <td><span style="display:inline-flex;align-items:center;gap:10px;font-weight:600"><span style="width:8px;height:8px;border-radius:999px;background:${bat ? 'var(--success)' : '#C2CCDA'}"></span>${esc(n.ten)}${bat ? '' : '<span class="pill xam" style="font-size:12px">Đang tắt</span>'}</span></td>
      <td style="font-family:var(--mono);font-size:13px">${esc(n.chat_id)}</td>
      <td>${n.che_do === 'tuyen' ? `<span style="font-size:13px;color:var(--text-2)">${esc(moTaVung(n))}</span>`
        : `<span class="chips">${(n.tinh || []).map((t) => `<span class="pill ${bat ? 'xanh' : 'xam'}" style="font-weight:500">${esc(t)}</span>`).join('')}</span>`}</td>
      <td>${soQuyen ? `${soQuyen} người` : 'Không ai · chỉ xem'}</td>
      <td><span style="display:flex;justify-content:flex-end;gap:4px">
        <button class="icon-btn" data-viec="sua" data-i="${i}" aria-label="Sửa nhóm ${esc(n.ten)}" title="Sửa">${icon('pencil', 's18')}</button>
        <button class="icon-btn" data-viec="thu" data-i="${i}" aria-label="Gửi tin thử vào nhóm ${esc(n.ten)}" title="Gửi tin thử">${icon('send', 's18')}</button>
        <button class="icon-btn" data-viec="bat" data-i="${i}" aria-label="${bat ? 'Tắt' : 'Bật'} nhóm ${esc(n.ten)}" title="${bat ? 'Tắt' : 'Bật'}">${icon('power', 's18')}</button>
        <button class="icon-btn nguy" data-viec="xoa" data-i="${i}" aria-label="Xoá nhóm ${esc(n.ten)}" title="Xoá">${icon('trash', 's18')}</button>
      </span></td></tr>`;
  }).join('');
  $$('#bang-nhom-phu button[data-viec]').forEach((b) => (b.onclick = () => viecNhomPhu(b.dataset.viec, +b.dataset.i)));
}

async function viecNhomPhu(viec, i) {
  const n = S.nhomPhu[i];
  if (viec === 'sua') return suaNhomPhu(n);
  if (viec === 'thu') {
    const r = await api().gui_thu_nhom($('#tg-token').value, n);
    return r.ok ? toast('thanh_cong', 'Đã gửi tin thử', `Kiểm tra nhóm ${n.ten} trên Telegram.`) : toast('loi', 'Gửi tin thử lỗi', r.loi);
  }
  if (viec === 'bat') {
    n.bat = n.bat === false;
    veNhomPhu();
    if (await luu(true)) toast('thanh_cong', `${n.bat ? 'Đã bật' : 'Đã tắt'} nhóm ${n.ten}`);
    return;
  }
  if (viec === 'xoa' && await xacNhan(`Xoá nhóm ${n.ten}?`, 'Nhóm đó sẽ không nhận tin nữa.', 'Xoá', true)) {
    S.nhomPhu.splice(i, 1);
    veNhomPhu();
    if (await luu(true)) toast('thanh_cong', `Đã xoá nhóm ${n.ten}`);
  }
}

const boDau = (t) => t.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/đ/g, 'd');

/* Ô chọn tỉnh (tìm + bấm chip) trong hộp sửa nhóm phụ. `chon` là Set tỉnh đang chọn. */
function oChonTinh(id, nhan) {
  return `<div class="truong" id="${id}-hop"><span class="nhan">${nhan}</span>
      <div style="position:relative"><span style="position:absolute;left:12px;top:11px;color:var(--muted)">${icon('search', 's16')}</span>
        <input id="${id}-tim" class="o" style="width:100%;padding-left:36px" placeholder="Tìm tỉnh…" aria-label="Tìm tỉnh — ${esc(nhan)}"></div>
      <div id="${id}" class="chon-tinh" role="group" aria-label="${esc(nhan)}"></div>
      <span class="goi-y"><span id="${id}-da-chon"></span> · <a href="#" id="${id}-het">Chọn hết</a> · <a href="#" id="${id}-bo">Bỏ hết</a></span></div>`;
}

function ganChonTinh(m, id, chon, trong) {
  const ve = () => {
    const tu = boDau(m.querySelector(`#${id}-tim`).value.trim());
    m.querySelector(`#${id}`).innerHTML = S.tinh.filter((t) => !tu || boDau(t).includes(tu)).map((t) =>
      `<button type="button" class="chip-tinh${chon.has(t) ? ' on' : ''}" aria-pressed="${chon.has(t)}" data-t="${esc(t)}">${esc(t)}</button>`).join('');
    m.querySelectorAll(`#${id} .chip-tinh`).forEach((b) => (b.onclick = () => { chon.has(b.dataset.t) ? chon.delete(b.dataset.t) : chon.add(b.dataset.t); ve(); }));
    m.querySelector(`#${id}-da-chon`).textContent = chon.size ? `Đã chọn ${chon.size}: ${S.tinh.filter((t) => chon.has(t)).join(', ')}` : trong;
  };
  m.querySelector(`#${id}-tim`).oninput = ve;
  m.querySelector(`#${id}-het`).onclick = (e) => { e.preventDefault(); S.tinh.forEach((t) => chon.add(t)); ve(); };
  m.querySelector(`#${id}-bo`).onclick = (e) => { e.preventDefault(); chon.clear(); ve(); };
  ve();
}

/* Mô tả vùng lọc của nhóm phụ cho bảng / thông báo. */
function moTaVung(n) {
  if (n.che_do === 'tuyen') {
    const gon = (ds) => (ds || []).length ? (ds.length > 6 ? `${ds.slice(0, 6).join(', ')} +${ds.length - 6}` : ds.join(', ')) : 'mọi tỉnh';
    return `Đi từ ${gon(n.tinh_di)} → đến ${gon(n.tinh_den)}`;
  }
  return `Đi/đến ${(n.tinh || []).join(', ')}`;
}

async function suaNhomPhu(cu) {
  const moi = !cu;
  const n = cu ? { ...cu } : { ma: await api().ma_moi(), ten: '', chat_id: '', tinh: [], che_do: 'hoac', tinh_di: [], tinh_den: [], nguoi_ra_lenh: '', bat: true };
  const chon = new Set(n.tinh || []), chonDi = new Set(n.tinh_di || []), chonDen = new Set(n.tinh_den || []);
  let cheDo = n.che_do === 'tuyen' ? 'tuyen' : 'hoac';
  const than = `
    <div class="truong"><label for="np-ten">Tên nhóm</label><input id="np-ten" class="o" value="${esc(n.ten)}" placeholder="Ví dụ: Đà Nẵng"></div>
    <div class="truong"><label for="np-chat">Chat ID</label>
      <div class="hang-o"><input id="np-chat" class="o so" value="${esc(n.chat_id)}" placeholder="-100…"><button id="np-lay" class="btn" type="button">Tự lấy Chat ID</button></div>
      <span class="goi-y">Thêm bot vào nhóm, gõ trong nhóm /start@tên_bot rồi bấm “Tự lấy Chat ID”.</span></div>
    <div class="truong"><span class="nhan">Cách lọc khách</span>
      <div class="phan-doan" role="radiogroup" aria-label="Cách lọc khách">
        <button type="button" role="radio" data-cd="hoac">Tỉnh đi hoặc tỉnh đến</button>
        <button type="button" role="radio" data-cd="tuyen">Theo tuyến: tỉnh đi → tỉnh đến</button></div>
      <span id="np-cd-goi-y" class="goi-y"></span></div>
    ${oChonTinh('np-tinh', 'Tỉnh nhận (tỉnh đi hoặc tỉnh đến)')}
    ${oChonTinh('np-di', 'Tỉnh đi')}
    ${oChonTinh('np-den', 'Tỉnh đến')}
    <div class="truong"><label for="np-quyen">ID được ra lệnh</label><input id="np-quyen" class="o" value="${esc(n.nguoi_ra_lenh)}" placeholder="Trống = không ai, mọi người chỉ xem">
      <span class="goi-y">Cách nhau dấu phẩy. Người dùng gõ /id trong nhóm để biết ID.</span></div>
    <label style="display:flex;align-items:center;justify-content:space-between;gap:16px;cursor:pointer"><span style="font-weight:500">Bật gửi cho nhóm này</span>
      <span class="cong-tac"><input type="checkbox" id="np-bat" ${n.bat !== false ? 'checked' : ''}><span></span></span></label>`;
  const veCheDo = (m) => {
    m.querySelectorAll('.phan-doan button').forEach((b) => { const on = b.dataset.cd === cheDo; b.classList.toggle('on', on); b.setAttribute('aria-checked', on); });
    m.querySelector('#np-tinh-hop').hidden = cheDo !== 'hoac';
    m.querySelector('#np-di-hop').hidden = m.querySelector('#np-den-hop').hidden = cheDo !== 'tuyen';
    m.querySelector('#np-cd-goi-y').textContent = cheDo === 'tuyen'
      ? 'Nhận khách có tỉnh đi thuộc ô “Tỉnh đi” VÀ tỉnh đến thuộc ô “Tỉnh đến”. Để trống 1 ô = không lọc chiều đó. Bài không rõ tỉnh đến vẫn nhận.'
      : 'Nhận khách có tỉnh đi HOẶC tỉnh đến nằm trong danh sách.';
  };
  const kq = await hop({
    tieuDe: moi ? 'Thêm nhóm theo tuyến' : `Sửa nhóm ${n.ten}`, rong: true, than,
    khiMo: (m) => {
      ganChonTinh(m, 'np-tinh', chon, 'Chưa chọn tỉnh nào');
      ganChonTinh(m, 'np-di', chonDi, 'Chưa chọn — nhận khách đi từ mọi tỉnh');
      ganChonTinh(m, 'np-den', chonDen, 'Chưa chọn — nhận khách đến mọi tỉnh');
      m.querySelectorAll('.phan-doan button').forEach((b) => (b.onclick = () => { cheDo = b.dataset.cd; veCheDo(m); }));
      veCheDo(m);
      m.querySelector('#np-lay').onclick = async () => {
        const r = await api().tim_chat($('#tg-token').value);
        if (!r.chat_id) return toast('canh_bao', 'Chưa thấy nhóm', r.loi || 'Thêm bot vào nhóm, gõ /start@tên_bot trong nhóm rồi bấm lại.');
        m.querySelector('#np-chat').value = r.chat_id;
        if (!m.querySelector('#np-ten').value.trim() && r.ten) m.querySelector('#np-ten').value = r.ten;
        api().da_dung_chat(r.chat_id);
        toast('thanh_cong', 'Đã lấy Chat ID', `${r.ten || ''} (${r.chat_id})`);
      };
    },
    nut: [{ chu: 'Huỷ', giaTri: null }, { chu: 'Lưu nhóm', loai: 'chinh-nut', kiem: (m) => {
      const ten = m.querySelector('#np-ten').value.trim();
      const chat = m.querySelector('#np-chat').value.replace(/\s+/g, '');
      const theoThuTu = (set) => S.tinh.filter((t) => set.has(t));
      const tinh = theoThuTu(chon), tinhDi = theoThuTu(chonDi), tinhDen = theoThuTu(chonDen);
      const thieuTinh = cheDo === 'tuyen' ? !tinhDi.length && !tinhDen.length : !tinh.length;
      const loi = !ten ? 'Nhập tên nhóm.' : !chat ? 'Nhập Chat ID (hoặc bấm “Tự lấy Chat ID”).'
        : thieuTinh ? (cheDo === 'tuyen' ? 'Chọn ít nhất 1 tỉnh đi hoặc tỉnh đến.' : 'Chọn ít nhất 1 tỉnh.')
        : chat === $('#tg-chat').value.replace(/\s+/g, '') ? 'Chat ID này đang là nhóm chính.'
        : S.nhomPhu.some((x) => x.ma !== n.ma && String(x.chat_id).replace(/\s+/g, '') === chat) ? 'Chat ID này đã có ở nhóm khác.' : '';
      if (loi) { toast('canh_bao', 'Thiếu thông tin', loi); return false; }
      return { ...n, ten, chat_id: chat, che_do: cheDo, tinh, tinh_di: tinhDi, tinh_den: tinhDen,
        nguoi_ra_lenh: m.querySelector('#np-quyen').value.trim(), bat: m.querySelector('#np-bat').checked };
    } }],
  });
  if (!kq) return;
  const i = S.nhomPhu.findIndex((x) => x.ma === kq.ma);
  if (i >= 0) S.nhomPhu[i] = kq; else S.nhomPhu.push(kq);
  veNhomPhu();
  if (await luu(true)) toast('thanh_cong', `Đã lưu nhóm ${kq.ten}`, moTaVung(kq));
}

/* ---------------- Nhật ký ---------------- */
const RE_EMOJI = /[\u{1F000}-\u{1FAFF}\u{2600}-\u{27BF}\u{2B00}-\u{2BFF}\u{23E9}-\u{23FA}]\u{FE0F}?/gu;   // giữ mũi tên →
function dongLog(l) {
  let chu = l.chu;
  const chia = chu.match(/^=====\s*(.*?)\s*=====$/);
  if (chia) return `<div class="ld-chia">${esc(chia[1].replace(/:\s*(\d+) bài cần xe mới/, ' · $1 khách mới'))}</div>`;
  let nick = '';
  const m = chu.match(/^\[([^\]\s]+)\]\s+(.*)$/s);
  if (m && S.nickServer.some((n) => n.ten === m[1])) { nick = m[1]; chu = m[2]; }
  const goc = chu.trim();
  let loai = '', ic = '';
  if (/^(❌|⛔|🛑)/.test(goc)) { loai = 'loi'; ic = 'x-circle'; }
  else if (/^⚠/.test(goc)) { loai = 'canh'; ic = 'alert'; }
  else if (/^(✔|✅|📤)/.test(goc)) { loai = 'khach'; ic = 'check'; }
  else if (/^📩|Telegram:/.test(goc)) { loai = 'lenh'; ic = 'send'; }
  else if (/^(Đọc \d|↺|\?|Lượt này quét|⏭)/.test(goc)) { loai = 'nhat'; }
  let noi = esc(goc.replace(RE_EMOJI, '').trim());
  noi = noi.replace(/(^|[^\d])(0\d{9})(?!\d)/g, (_, a, s) => `${a}<b class="sdt">${s}</b>`);
  const mn = nick ? mauNick(nick) : null;
  return `<div class="ld ${loai}"><span class="g">${esc(l.gio)}</span>${nick ? `<span class="n" style="background:${mn[2]};color:${mn[3]}">${esc(nick)}</span>` : ''}${ic ? icon(ic, 's14') : ''}<span class="c">${noi}</span></div>`;
}
function themLog(ds) {
  if (!ds.length) return;
  const el = $('#log');
  const cuoi = el.scrollHeight - el.scrollTop - el.clientHeight < 40;   // đang ở cuối thì tự cuộn theo
  const trong = el.querySelector('.log-trong');
  if (trong) trong.remove();
  el.insertAdjacentHTML('beforeend', ds.map(dongLog).join(''));
  while (el.childElementCount > 2000) el.firstElementChild.remove();
  if (cuoi) el.scrollTop = el.scrollHeight;
}
function cuonLogXuong() { const el = $('#log'); el.scrollTop = el.scrollHeight; }

/* ---------------- Cập nhật mỗi giây ---------------- */
function capNhat(t) {
  S.t = t;
  const tt = t.che_do;
  const chuTT = TEN_TT[tt] + (t.tu_dong && tt !== 'nghi' && tt !== 'dang_nhap' ? ' · tự động' : '');
  for (const id of ['#badge-tt', '#ben-tt']) {
    const b = $(id);
    b.className = `badge${id === '#ben-tt' ? ' nho' : ''} tt-${tt}`;
    b.lastElementChild.textContent = chuTT;
  }
  const ban = t.dang_chay || t.dang_dang_nhap;
  $('#nut-tu-dong').disabled = ban;
  $('#nut-mot-lan').disabled = ban;
  $('#nut-dung').disabled = !t.dang_chay;
  $('#nut-them-nick').disabled = ban;
  $('#nut-dang-nhap').disabled = ban || !S.nickChon;
  $('#dai-dang-nhap').classList.toggle('an', !t.dang_dang_nhap);
  $('#dai-nick').textContent = t.nick_dang_nhap || '';

  $('#so-hom-nay').textContent = t.khach_hom_nay ?? '…';
  if (t.luot_cuoi) {
    $('#so-luot-cuoi').textContent = t.luot_cuoi.gio;
    const g = t.luot_cuoi.giay;
    $('#phu-luot-cuoi').textContent = `${t.luot_cuoi.so} khách mới` + (g != null ? ` · ${g < 60 ? g + ' giây' : Math.round(g / 60) + ' phút'}` : '');
  }
  if (tt === 'dang_quet') { $('#so-luot-sau').textContent = '…'; $('#phu-luot-sau').textContent = 'đang quét lượt hiện tại'; }
  else if (t.luot_sau && t.con_giay != null) {
    $('#so-luot-sau').textContent = t.luot_sau;
    $('#phu-luot-sau').textContent = `còn ${dongHo(t.con_giay)}` + (tt === 'nghi_dem' ? ' · nghỉ đêm' : ` · chu kỳ ${t.chu_ky} phút`);
  } else { $('#so-luot-sau').textContent = '—'; $('#phu-luot-sau').textContent = 'chưa bật quét tự động'; }
  $('#so-cho-gui').textContent = t.cho_gui;
  $('#phu-cho-gui').textContent = t.cho_gui ? 'khách chưa gửi qua /file' : 'đã gửi hết';
  $('#tg-cho').textContent = t.cho_gui ? `${t.cho_gui} khách đang chờ` : 'Không có khách chờ';
  const dem = $('#log-dem');
  if (tt === 'dang_quet') { dem.classList.remove('an'); dem.lastElementChild.textContent = 'Đang quét'; }
  else if (t.con_giay != null) { dem.classList.remove('an'); dem.lastElementChild.textContent = `Lượt sau ${dongHo(t.con_giay)}`; }
  else dem.classList.add('an');

  S.nickServer = t.nick || [];
  const dangQuet = S.nickServer.filter((n) => n.so_nhom);
  $('#ben-ds-nick').innerHTML = dangQuet.length ? dangQuet.map((n) =>
    `<div class="ben-nick-dong">${avatar(n.ten)}<span class="ten">${esc(n.ten)}</span><span class="so">${n.so_nhom} nhóm</span></div>`).join('')
    : '<span class="goi-y">Chưa giao nhóm nào</span>';
  veNick();
  if (t.log.length) { themLog(t.log); S.sauLog = t.log[t.log.length - 1].id; }
  for (const tb of t.thong_bao) { toast(tb.loai, tb.tieu_de, tb.noi_dung, 0); S.sauTb = tb.id; }
}

async function vong() {
  try { capNhat(await api().tom_tat(S.sauLog, S.sauTb)); } catch (e) { /* tool đang bận, lần sau thử lại */ }
  setTimeout(vong, 1000);
}

/* ---------------- Gắn sự kiện ---------------- */
function ganSuKien() {
  $$('.menu button').forEach((b) => (b.onclick = () => chuyenTrang(b.dataset.trang)));
  $('#nut-luu').onclick = () => luu();
  document.addEventListener('keydown', (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 's') { e.preventDefault(); if (!S.hopMo) luu(); }
  });
  // Mọi ô cài đặt: sửa là đánh dấu "chưa lưu"
  for (const id of [...Object.keys(O_SO), ...Object.keys(O_CHU), ...Object.keys(O_TICH), 'o-can', 'o-loai', 'o-nhom']) {
    $('#' + id).addEventListener(['checkbox'].includes($('#' + id).type) ? 'change' : 'input', daSua);
  }
  $('#o-can').addEventListener('input', demTuKhoa);
  $('#o-loai').addEventListener('input', demTuKhoa);
  $('#o-nhom').addEventListener('input', () => veNick());

  const bat = async (tuDong) => {
    if (S.sua) await api().nhap(thuThap());
    const r = await api().bat_dau(tuDong);
    if (!r.ok) return toast('canh_bao', 'Chưa bắt đầu được', r.loi);
    if (S.sua) { S.sua = false; $('#chua-luu').classList.add('an'); }
  };
  $('#nut-tu-dong').onclick = () => bat(true);
  $('#nut-mot-lan').onclick = () => bat(false);
  $('#nut-dung').onclick = () => api().dung();
  const guiFile = async () => {
    if (S.sua && !(await luu(true))) return;
    const r = await api().gui_file_ngay();
    r.ok ? toast('thong_tin', 'Đang gửi file khách mới', 'Kết quả hiện trong nhật ký.') : toast('canh_bao', 'Chưa gửi được', r.loi);
  };
  $('#nut-gui-file').onclick = guiFile;
  $('#nut-gui-file-2').onclick = guiFile;
  const moExcel = async () => { const r = await api().mo_excel($('#cd-excel').value); if (!r.ok) toast('thong_tin', 'Chưa có file', r.loi); };
  $('#nut-mo-excel').onclick = moExcel;
  $('#nut-mo-excel-2').onclick = moExcel;
  $('#nut-chon-excel').onclick = async () => { const f = await api().chon_excel($('#cd-excel').value); if (f) { $('#cd-excel').value = f; daSua(); } };
  $('#nut-mo-log').onclick = () => api().mo_nhat_ky();
  $('#nut-xoa-log').onclick = () => { $('#log').innerHTML = '<div class="log-trong">Đã xoá màn hình. Nhật ký đầy đủ vẫn còn trong file.</div>'; };

  $('#nut-them-nick').onclick = async () => {
    const ten = await nhapChu('Thêm nick Facebook', 'Đặt tên ngắn gọn cho nick, ví dụ nick_chinh. Chrome sẽ mở ra để bạn đăng nhập Facebook.', 'Tên nick', 'nick_moi');
    if (!ten) return;
    const r = await api().them_nick(ten);
    if (!r.ok) return toast('loi', 'Chưa thêm được nick', r.loi);
    if (!S.nhomNick[r.ten]) S.nhomNick[r.ten] = [];
    chonNick(r.ten);
    daSua();
  };
  $('#nut-dang-nhap').onclick = async () => { const r = await api().dang_nhap(S.nickChon); if (!r.ok) toast('canh_bao', 'Chưa mở được Chrome', r.loi); };
  $('#nut-xong-dn').onclick = () => api().xong_dang_nhap();

  $('#nut-hien-token').onclick = () => {
    const o = $('#tg-token'), hien = o.type === 'password';
    o.type = hien ? 'text' : 'password';
    $('#nut-hien-token').innerHTML = icon(hien ? 'eye-off' : 'eye', 's18');
    $('#nut-hien-token').setAttribute('aria-label', hien ? 'Ẩn token' : 'Hiện token');
  };
  $('#nut-lay-chat').onclick = async () => {
    const r = await api().tim_chat($('#tg-token').value);
    if (!r.chat_id) return toast('canh_bao', 'Chưa lấy được Chat ID', r.loi);
    if (r.ten && !(await xacNhan('Lấy Chat ID', `Dùng chat “${r.ten}” (Chat ID ${r.chat_id})?\nTin nhắn, file và lệnh sẽ chuyển sang chat này.`, 'Dùng chat này'))) return;
    $('#tg-chat').value = r.chat_id;
    api().da_dung_chat(r.chat_id);
    if (await luu(true)) toast('thanh_cong', 'Đã lấy Chat ID', r.chat_id);
  };
  $('#nut-gui-thu').onclick = async () => {
    const r = await api().gui_thu($('#tg-token').value, $('#tg-chat').value);
    r.ok ? toast('thanh_cong', 'Đã gửi tin thử', 'Kiểm tra Telegram.') : toast('loi', 'Gửi tin thử lỗi', r.loi);
  };
  $('#nut-them-nhom').onclick = () => suaNhomPhu(null);

  $('#cd-tu-mo').onchange = async (e) => {
    const r = await api().doi_tu_khoi_dong(e.target.checked);
    if (!r.ok) { e.target.checked = !e.target.checked; toast('loi', 'Chưa đổi được', r.loi); } else toast('thanh_cong', r.loi || 'Đã lưu');
  };
  $('#cd-tu-quet').onchange = async (e) => {
    const r = await api().doi_tu_quet(e.target.checked);
    r.ok ? toast('thanh_cong', e.target.checked ? 'Mở tool sẽ tự quét' : 'Mở tool sẽ không tự quét') : toast('loi', 'Chưa lưu được', r.loi);
  };
}

async function batDau() {
  ganSuKien();
  const d = await api().khoi_tao();
  napCaiDat(d.cai_dat);
  S.nickServer = d.nick || [];
  veNick();
  chuyenTrang('tong_quan');
  vong();
}
// Bấm nút đóng cửa sổ khi đang quét: Python không đóng ngay mà gọi hàm này để hỏi lại
window.hoiThoat = async () => {
  if (S.hopMo) return;
  if (!(await xacNhan('Thoát tool?', 'Tool đang quét. Thoát thì lượt quét dừng lại, Chrome được đóng gọn rồi tool mới tắt.', 'Thoát', true))) return;
  toast('thong_tin', 'Đang dừng và đóng Chrome…', 'Tool sẽ tự tắt trong vài giây.', 0);
  api().thoat();
};
window.addEventListener('pywebviewready', batDau);
