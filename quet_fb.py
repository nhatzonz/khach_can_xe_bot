"""
Mở Chrome với profile đã đăng nhập, quét bài mới trong các nhóm Facebook,
lọc bài "cần xe", lưu Excel và báo Telegram.

Ghi chú về Facebook:
  - Dùng Chrome thật (channel="chrome") và tắt cờ AutomationControlled, giống
    tool_auto, để Facebook không đá phiên đăng nhập.
  - Giao diện Facebook đổi thường xuyên, nên mỗi chỗ đọc dữ liệu đều có vài
    cách dự phòng; đọc hỏng một bài thì bỏ qua bài đó chứ không dừng cả lượt.
  - Đọc chậm, nghỉ giữa các nhóm: quét quá dày dễ bị khoá tính năng/checkpoint.
"""
import hashlib
import json
import os
import random
import re
import threading
import time
from datetime import datetime, timedelta
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

import chong_ban
import chong_trung
import gui_dinh_ky
import loc_bai
import luu_tru
import thong_bao
from paths import PROFILES_DIR, TRANG_THAI_NHOM_FILE

DUONG_DAN_CHECKPOINT = ("/checkpoint", "/login", "/two_step_verification", "/two_factor", "/disabled")


class DungLai(Exception):
    """Người dùng bấm Dừng."""


class LoiFacebook(Exception):
    """Lỗi cần người dùng xử lý (checkpoint, hết phiên đăng nhập...)."""


# ======================== TRÌNH DUYỆT ========================

def danh_sach_tai_khoan():
    if not os.path.isdir(PROFILES_DIR):
        return []
    return sorted(d for d in os.listdir(PROFILES_DIR) if os.path.isdir(os.path.join(PROFILES_DIR, d)))


def thu_muc_profile(ten):
    ten = re.sub(r"[^\w\-]+", "_", ten.strip(), flags=re.UNICODE).strip("_") or "tai_khoan"
    return os.path.join(PROFILES_DIR, ten)


def mo_chrome(p, profile_dir, an=False):
    os.makedirs(profile_dir, exist_ok=True)
    try:
        return p.chromium.launch_persistent_context(
            profile_dir,
            channel="chrome",
            headless=an,
            slow_mo=60,
            viewport={"width": 1280, "height": 900},
            locale="vi-VN",
            args=["--disable-blink-features=AutomationControlled"],
        )
    except Exception as e:
        s = str(e).lower()
        if "chrome" in s and "executable" in s:
            raise LoiFacebook(
                "Không tìm thấy Google Chrome. Hãy cài Chrome tại "
                "https://www.google.com/chrome rồi mở lại tool."
            ) from e
        if "user data directory is already in use" in s or "processsingleton" in s:
            raise LoiFacebook(
                "Profile này đang được một cửa sổ Chrome khác dùng. "
                "Đóng cửa sổ Chrome đăng nhập trước rồi quét lại."
            ) from e
        raise


def lay_trang(context):
    page = context.pages[0] if context.pages else context.new_page()
    page.set_default_timeout(30000)
    return page


def da_dang_nhap(context):
    try:
        for c in context.cookies():
            if c.get("name") == "c_user" and c.get("value") and c.get("domain", "").lstrip(".").endswith("facebook.com"):
                return True
    except Exception:
        pass
    return False


def kiem_tra_checkpoint(page):
    duong_dan = urlparse(page.url or "").path.lower().rstrip("/")
    if any(duong_dan == p or duong_dan.startswith(p + "/") for p in DUONG_DAN_CHECKPOINT):
        raise LoiFacebook(
            "Facebook yêu cầu đăng nhập lại hoặc xác minh tài khoản. "
            "Bấm 'Đăng nhập / mở Chrome' để xử lý rồi quét lại."
        )


def dang_nhap(ten_tai_khoan, su_kien_xong, log):
    """Mở Chrome cho người dùng tự đăng nhập. Chờ tới khi bấm 'Xong' hoặc đóng Chrome."""
    profile = thu_muc_profile(ten_tai_khoan)
    with sync_playwright() as p:
        context = mo_chrome(p, profile, an=False)
        page = lay_trang(context)
        page.goto("https://www.facebook.com/", wait_until="domcontentloaded")
        da_co_san = da_dang_nhap(context)
        if da_co_san:
            log("Profile này đã đăng nhập sẵn. Kiểm tra trong Chrome rồi đóng Chrome hoặc bấm 'Đã đăng nhập xong'.")
        else:
            log("Đã mở Chrome. Hãy đăng nhập Facebook — tool sẽ tự nhận ra khi bạn đăng nhập xong.")
        lan_thay = 0
        while not su_kien_xong.is_set():
            try:
                if not context.pages:
                    break
                context.pages[0].wait_for_timeout(1000)
            except Exception:
                break
            # Tự nhận biết đăng nhập xong: có cookie c_user và đã rời trang login/checkpoint
            # vài giây liên tiếp (để không đóng Chrome giữa bước xác thực 2 lớp).
            if not da_co_san and da_dang_nhap(context):
                try:
                    duong_dan = urlparse(context.pages[0].url).path.lower()
                except Exception:
                    duong_dan = ""
                lan_thay = lan_thay + 1 if not any(duong_dan.startswith(p) for p in DUONG_DAN_CHECKPOINT) else 0
                if lan_thay >= 5:
                    log("Đã nhận ra đăng nhập thành công, đang lưu và đóng Chrome...")
                    break
        ok = da_dang_nhap(context)
        try:
            context.close()
        except Exception:
            pass
    log("✅ Đã lưu đăng nhập." if ok else "⚠ Chưa thấy đăng nhập thành công, hãy thử lại.")
    return ok


# ======================== ĐỌC BÀI TRONG NHÓM ========================

def chuan_hoa_link_nhom(s):
    s = s.strip()
    if not s:
        return ""
    if not s.startswith("http"):
        s = "https://www.facebook.com/groups/" + s.strip("/")
    for cu in ("://m.facebook.com", "://web.facebook.com", "://mbasic.facebook.com", "://facebook.com"):
        s = s.replace(cu, "://www.facebook.com")
    s = s.split("?")[0].rstrip("/")
    return s


_JS_DS_BAI = r"""
  const feed = document.querySelector('[role="feed"]');
  const items = feed ? Array.from(feed.children)
                     : Array.from(document.querySelectorAll('[role="article"]'))
                         .filter(a => !a.parentElement.closest('[role="article"]'));
"""

# Bước 1: bấm "Xem thêm" ở các bài chưa đọc. Facebook cần một lúc mới bung
# xong nội dung, nên đọc ở bước 2 sau khi đã chờ — đọc ngay sẽ ra chữ bị cụt.
_JS_BUNG_XEM_THEM = r"""
() => {
""" + _JS_DS_BAI + r"""
  let dem = 0;
  for (const it of items) {
    if (it.dataset.tqd === '1') continue;
    const khop = Array.from(it.querySelectorAll('[role="button"], span, div')).filter(b => {
      const t = (b.textContent || '').trim();
      return t === 'Xem thêm' || t === 'See more';
    });
    if (!khop.length) continue;
    // Chỉ bấm 1 lần mỗi bài: bấm nhiều lớp lồng nhau có thể vừa mở ra lại thu vào
    const nut = khop.find(b => b.getAttribute('role') === 'button') || khop[khop.length - 1];
    try { nut.click(); dem++; } catch (e) {}
  }
  return dem;
}
"""

# Bước 1b: với một số nick (thường là nick mới), Facebook để link mốc thời gian dạng giả
# "?__cft__…" và chỉ điền link bài thật khi chuột rê qua. Giả lập rê chuột lên các link đó
# ở những bài chưa đọc, chờ một chút rồi mới đọc.
_JS_HIEN_LINK = r"""
() => {
""" + _JS_DS_BAI + r"""
  let dem = 0;
  for (const it of items) {
    if (it.dataset.tqd === '1') continue;
    for (const a of it.querySelectorAll('a[href]')) {
      const h = a.getAttribute('href') || '';
      if (!(h.startsWith('?__cft__') || h === '#')) continue;
      for (const ev of ['mouseover', 'mouseenter', 'focusin', 'focus']) {
        const Loai = ev.startsWith('focus') ? FocusEvent : MouseEvent;
        a.dispatchEvent(new Loai(ev, {bubbles: ev === 'mouseover' || ev === 'focusin'}));
      }
      dem++;
    }
  }
  return dem;
}
"""

# Bước 2: đọc các bài đang hiển thị trong feed mà chưa đọc lần nào.
_JS_DOC_BAI = r"""
() => {
""" + _JS_DS_BAI + r"""
  const CUT = /(?:…|\.\.\.)?\s*(?:Xem thêm|See more)\s*$/;
  const kq = [];
  for (const it of items) {
    if (it.dataset.tqd === '1') continue;
    let noiDung = '';
    const msg = it.querySelector('[data-ad-rendering-role="story_message"], [data-ad-comet-preview="message"], [data-ad-preview="message"]');
    if (msg) noiDung = msg.innerText;
    const duPhong = !(noiDung || '').trim();
    if (duPhong) {
      // Bài nền màu / không có khung message: lấy chữ của bài, cắt trước phần nút Thích/Bình luận
      const t = it.innerText || '';
      const cat = t.search(/\n(Thích|Like|Tất cả cảm xúc|All reactions)\s*\n/);
      noiDung = cat > 0 ? t.slice(0, cat) : t;
    }
    noiDung = (noiDung || '').trim();
    // Ảnh chụp chữ: Facebook tự mô tả ảnh kiểu "Có thể là hình ảnh về văn bản cho biết 'CẦN XE...'"
    // -> lấy phần chữ trong ngoặc, gộp vào nội dung để lọc và tách thông tin như bài thường.
    const chuAnh = [];
    for (const img of it.querySelectorAll('img[alt]')) {
      const alt = img.getAttribute('alt') || '';
      const m = alt.match(/(?:cho biết|that says)\s*["“'‘]([\s\S]+?)["”'’]\s*$/i);
      if (m && m[1].trim().length > 5 && !chuAnh.includes(m[1].trim())) chuAnh.push(m[1].trim());
    }
    // Bài chỉ có ảnh: phần chữ "dự phòng" ở trên chỉ là tên + giờ đăng, bỏ đi, dùng chữ trong ảnh
    if (duPhong && chuAnh.length) noiDung = '';
    if (!noiDung && !chuAnh.length) continue;   // chưa tải xong, để lần sau
    if (CUT.test(noiDung)) {
      // Vẫn còn cụt: để lần cuộn sau bấm và đọc lại, tối đa 3 lần rồi lấy phần đang có
      const lan = parseInt(it.dataset.tqdThu || '0') + 1;
      it.dataset.tqdThu = String(lan);
      if (lan < 3) continue;
      noiDung = noiDung.replace(CUT, '').trim() + ' …';
    }
    if (chuAnh.length) noiDung = (noiDung ? noiDung + '\n' : '') + '[Chữ trong ảnh] ' + chuAnh.join(' | ');
    const tg = it.querySelector('[data-ad-rendering-role="profile_name"] a, [data-ad-rendering-role="profile_name"], h2 a, h3 a, h4 a, strong a');
    // Link bài = link đầu tiên trỏ tới bài viết (bài chia sẻ thì link sau là của bài gốc).
    // Chữ của chính link đó là thời gian đăng: "18 phút", "Hôm qua lúc 14:30"...
    // Có nick bị Facebook xáo chữ trên link (ký tự U+034F / ảnh SVG): khi đó lấy giờ từ nhãn ẩn
    // aria-describedby ("Thứ Hai, 7 Tháng 12, 2026 lúc 19:52") hoặc aria-labelledby ("36 phút, 36 phút trước").
    const nhan = (a, thuoc_tinh) => {
      const id = a.getAttribute(thuoc_tinh);
      const el = id && document.getElementById(id);
      return el ? (el.innerText || el.textContent || '').trim() : '';
    };
    let link = '', thoiGian = '', conGia = false;
    for (const a of it.querySelectorAll('a[href]')) {
      const h = a.href || '';
      if ((a.getAttribute('href') || '').startsWith('?__cft__')) conGia = true;
      if (/\/groups\/[^/]+\/(posts|permalink)\/\d+/.test(h) || /story_fbid=|\/permalink\.php/.test(h)) {
        link = h;
        const chu = (a.getAttribute('aria-label') || a.innerText || '').trim();
        thoiGian = nhan(a, 'aria-describedby')
          || (chu && !chu.includes('\u034f') ? chu : '')
          || nhan(a, 'aria-labelledby').split(',')[0].trim();
        break;
      }
    }
    if (!link && conGia) {
      // Link bài chưa được điền: để lần cuộn sau rê chuột lại, tối đa 3 lần rồi đọc không link
      const lan = parseInt(it.dataset.tqdLink || '0') + 1;
      it.dataset.tqdLink = String(lan);
      if (lan < 3) continue;
    }
    it.dataset.tqd = '1';
    // Tên hay dính thêm "· Theo dõi" / "Chỉ báo trạng thái online": lấy dòng tên thật đầu tiên
    let ten = '';
    if (tg) {
      ten = (tg.innerText || '').split('\n').map(x => x.replace(/[·•]/g, '').trim())
        .find(x => x && !/^(Theo dõi|Follow|Tham gia|Join|Chỉ báo trạng thái online|Đang hoạt động)$/i.test(x)) || '';
    }
    kq.push({noi_dung: noiDung, nguoi_dang: ten, link: link, thoi_gian_dang: thoiGian});
  }
  return kq;
}
"""


def _rut_gon_link(link):
    m = re.search(r"https://(?:www|web|m|mbasic)\.facebook\.com(/groups/[^/]+/(?:posts|permalink)/\d+)", link or "")
    if m:
        return "https://www.facebook.com" + m.group(1) + "/"
    return (link or "").split("&__cft__")[0].split("?__cft__")[0]


def _khoa_bai(link, nguoi_dang, noi_dung):
    m = re.search(r"/(?:posts|permalink)/(\d+)|story_fbid=(\d+)", link or "")
    if m:
        return "id:" + (m.group(1) or m.group(2))
    return khoa_noi_dung(nguoi_dang, noi_dung)


def khoa_noi_dung(nguoi_dang, noi_dung):
    """Nhận diện bài theo người đăng + nội dung, cho nick mà Facebook không hiện link bài.

    Bỏ phần chữ trong ảnh, dấu câu, khoảng trắng: các nick đọc cùng 1 bài phải ra cùng khoá.
    """
    chu = re.sub(r"\[Chữ trong ảnh\].*", "", noi_dung or "", flags=re.S)
    chu = re.sub(r"[^a-z0-9]", "", loc_bai.bo_dau(chu)) or re.sub(r"[^a-z0-9]", "", loc_bai.bo_dau(noi_dung))
    ten = re.sub(r"[^a-z0-9]", "", loc_bai.bo_dau(nguoi_dang))
    return "h:" + hashlib.sha1(f"{ten}|{chu[:200]}".encode()).hexdigest()


# Cùng người + cùng nội dung chưa chắc là cùng 1 bài (khách đăng lại y nguyên): chỉ tin trong 24 giờ
NHO_THEO_NOI_DUNG_GIAY = chong_trung.CUA_SO_TRUNG_GIO * 3600


def _da_xem(khoa, da_quet):
    luc = da_quet.get(khoa)
    if luc is None:
        return False
    return not khoa.startswith("h:") or time.time() - luc < NHO_THEO_NOI_DUNG_GIAY


def _ten_nhom(page, link):
    for sel in ['[role="main"] h1', "h1"]:
        try:
            t = page.locator(sel).first.inner_text(timeout=3000).strip()
            if t:
                return t
        except Exception:
            pass
    return link.rsplit("/", 1)[-1]


def _ngu(giay, dung):
    het = time.time() + giay
    while time.time() < het:
        if dung.is_set():
            raise DungLai()
        time.sleep(0.3)


def _cuon_nhu_nguoi(page, dung):
    """Cuộn thành vài nhịp ngắn, xa gần khác nhau, thỉnh thoảng cuộn ngược lên một chút."""
    con_lai = chong_ban.khoang_cuon()
    while con_lai > 0:
        buoc = min(con_lai, random.randint(250, 700))
        page.mouse.wheel(0, buoc)
        con_lai -= buoc
        _ngu(random.uniform(0.15, 0.6), dung)
    if random.random() < 0.15:
        page.mouse.wheel(0, -random.randint(150, 500))
    _ngu(chong_ban.nghi_sau_cuon(), dung)


# ---- Trạng thái từng nhóm: lần quét thành công cuối (mục E) ----

def _doc_trang_thai_nhom():
    try:
        with open(TRANG_THAI_NHOM_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _ghi_trang_thai_nhom(d):
    tam = TRANG_THAI_NHOM_FILE + ".tmp"
    with open(tam, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tam, TRANG_THAI_NHOM_FILE)


def _bi_dao_thu_tu(cac_gio):
    """Nhóm không sắp theo bài mới nhất? (mục D)

    Feed đúng thứ tự thì giờ đăng giảm dần. Đếm số lần bài phía dưới lại mới hơn
    bài phía trên quá 1 giờ (giờ tương đối của Facebook chỉ chính xác cỡ 1 giờ).
    Bỏ qua 3 bài đầu vì bài ghim thường nằm trên cùng.
    """
    g = [t for t in cac_gio[3:] if t]
    if len(g) < 6:
        return False
    dao = sum(1 for a, b in zip(g, g[1:]) if b - a > timedelta(hours=1))
    return dao / (len(g) - 1) > 0.3


# Dừng cuộn khi gặp liên tiếp bấy nhiêu bài "đã xem hoặc cũ hơn lần quét trước"
CHUOI_DA_XEM = 3
CHUOI_DA_XEM_KHI_DAO = 6        # nhóm không sắp theo thứ tự: phải chắc chắn hơn mới dừng
CUON_TOI_THIEU = 2              # cuộn ít nhất 2 lần để vượt qua bài ghim trên cùng
CUON_TOI_THIEU_KHI_DAO = 5
LE_MOC_PHUT = 15                # lùi mốc lần quét trước thêm 15 phút cho chắc


def quet_nhom(page, link_nhom, cfg, da_quet, moc_truoc, dung, log, bao=None, tiep_quan=False):
    """Đọc bài trong 1 nhóm, cuộn tới khi gặp lại bài đã xem ở lượt trước (mục A).

    `moc_truoc`: thời điểm quét thành công cuối của nhóm (None nếu chưa quét bao giờ).
    `da_quet` chỉ được ĐỌC ở đây. Bài mới đọc được ghi vào `kq["da_xem_moi"]`; người gọi
    chỉ gộp vào da_quet SAU KHI đã lưu Excel xong — nhóm lỗi giữa chừng hay bấm Dừng thì
    các bài đó chưa bị đánh dấu, lượt sau đọc lại được, không mất khách.

    `tiep_quan`: lượt trước do nick khác quét. Nick này không thấy giờ đăng thì gặp vài bài đã biết
    là coi phần bên dưới là bài cũ: chỉ ghi nhớ, không báo, và dừng sớm.

    Trả về dict: tim_thay, xem_lai, da_xem_moi, hoan_tat (False = chưa đọc trọn vẹn,
    không được cập nhật mốc lần quét thành công).
    """
    bay_gio = datetime.now()
    lui_toi_da = bay_gio - timedelta(hours=max(1, float(cfg.get("lui_toi_da_gio", 24))))
    moc = max(moc_truoc - timedelta(minutes=LE_MOC_PHUT), lui_toi_da) if moc_truoc else lui_toi_da
    cuon_toi_da = max(3, int(cfg.get("cuon_toi_da", 30)))

    url = link_nhom + "/?sorting_setting=CHRONOLOGICAL"
    try:
        page.goto(url, wait_until="domcontentloaded")
    except Exception as e:
        log(f"  ⚠ Mở nhóm lỗi, thử lại sau 10 giây: {str(e).splitlines()[0][:120]}")
        _ngu(10, dung)
        page.goto(url, wait_until="domcontentloaded")
    _ngu(random.uniform(3.5, 7), dung)
    kiem_tra_checkpoint(page)
    if not da_dang_nhap(page.context):
        raise LoiFacebook("Phiên đăng nhập đã hết. Bấm 'Đăng nhập / mở Chrome' để đăng nhập lại.")
    ten = _ten_nhom(page, link_nhom)
    log(f"  Nhóm: {ten}" + (f" (đọc bù từ {moc:%H:%M %d/%m})" if not moc_truoc or bay_gio - moc > timedelta(hours=1) else ""))

    tim_thay, xem_lai = [], []
    da_xem_moi = {}
    da_doc = moi_doc = 0
    chuoi_cu = chuoi_qua_han = lan_trong = loi_doc = 0
    cac_gio = []
    dao_thu_tu = False
    khong_link = khong_ro_gio = so_da_biet = 0
    ly_do = "đủ số lần cuộn tối đa"
    lan = 0
    while True:
        try:
            if page.evaluate(_JS_BUNG_XEM_THEM):
                _ngu(random.uniform(1.2, 2.2), dung)
            if page.evaluate(_JS_HIEN_LINK):
                _ngu(random.uniform(0.6, 1.2), dung)
            cac_bai = page.evaluate(_JS_DOC_BAI)
            loi_doc = 0
        except Exception as e:
            log(f"  ⚠ Lỗi đọc bài: {e}")
            cac_bai = []
            loi_doc += 1
        lan_trong = lan_trong + 1 if not cac_bai else 0

        for b in cac_bai:
            da_doc += 1
            # Dòng chứa ký tự vô hình U+034F là chữ giao diện bị Facebook xáo, không phải lời khách
            b["noi_dung"] = "\n".join(d for d in b["noi_dung"].split("\n") if "\u034f" not in d).strip() or b["noi_dung"]
            luc_dang = loc_bai.doc_thoi_gian_dang(b.get("thoi_gian_dang", ""), bay_gio)
            cac_gio.append(luc_dang)
            khoa = _khoa_bai(b["link"], b["nguoi_dang"], b["noi_dung"])

            # Bài quá cũ (trước giới hạn đọc lùi): không lưu, đếm để biết đã lùi đủ xa
            if luc_dang and luc_dang < lui_toi_da:
                chuoi_qua_han += 1
                if not _da_xem(khoa, da_quet):
                    da_xem_moi[khoa] = time.time()
                continue
            chuoi_qua_han = 0

            khong_link += khoa.startswith("h:")
            khoa_nd = khoa_noi_dung(b["nguoi_dang"], b["noi_dung"])
            da_xem = _da_xem(khoa, da_quet) or khoa in da_xem_moi
            # Ghi kèm khoá nội dung để nick khác (không thấy link) tiếp quản nhóm vẫn nhận ra bài.
            # Bài còn nằm trên nhóm thì làm mới mốc giờ, kẻo bài ghim 24 giờ lại bị báo 1 lần.
            da_xem_moi[khoa_nd] = time.time()
            cu_hon_moc = bool(luc_dang and luc_dang < moc)
            chuoi_cu = chuoi_cu + 1 if (da_xem or cu_hon_moc) else 0
            if da_xem:
                so_da_biet += 1
                continue
            da_xem_moi[khoa] = time.time()
            moi_doc += 1
            if not luc_dang and (not moc_truoc or (tiep_quan and so_da_biet >= CHUOI_DA_XEM)):
                khong_ro_gio += 1   # không biết giờ đăng, có thể là bài cũ hàng tuần
                continue

            loai, tu_khoa = loc_bai.phan_loai(b["noi_dung"], cfg["tu_khoa_can"], cfg["tu_khoa_loai"])
            if loai == "loai":
                continue
            pt = loc_bai.phan_tich(b["noi_dung"])
            if loai == "khac" and not (cfg.get("luu_bai_xem_lai", True) and loc_bai.nen_xem_lai(pt)):
                continue
            bai = {
                "thoi_diem": bay_gio.strftime("%d/%m/%Y %H:%M"),
                "thoi_gian_dang": luc_dang.strftime("%d/%m/%Y %H:%M") if luc_dang else "",
                "nhom": ten,
                "nguoi_dang": b["nguoi_dang"],
                "noi_dung": b["noi_dung"],
                "link": _rut_gon_link(b["link"]) or link_nhom,
                "tu_khoa": tu_khoa,
                "khoa": khoa,
                **pt,
            }
            tuyen = f"{bai['tinh_di'] or bai['noi_di'] or '?'} → {bai['tinh_den'] or bai['noi_den'] or '?'}"
            if loai == "can_xe":
                tim_thay.append(bai)
                log(f"  ✔ [{b.get('thoi_gian_dang') or '?'}] {bai['nguoi_dang']}: {tuyen} | {bai['sdt'] or 'không có SĐT'}")
                if bao:
                    bao.thay(bai)   # nhắn Telegram NGAY, không chờ quét xong cả nhóm
            else:
                xem_lai.append(bai)
                log(f"  ? [{b.get('thoi_gian_dang') or '?'}] cần xem lại — {bai['nguoi_dang']}: {tuyen} | {bai['sdt']}")

        if not dao_thu_tu and _bi_dao_thu_tu(cac_gio):
            dao_thu_tu = True
            log("  ⚠ Nhóm này có vẻ không sắp theo bài mới nhất — sẽ cuộn sâu hơn để không sót bài.")

        # ---- Điều kiện dừng cuộn ----
        # Không có link thì "đã xem" chỉ là đoán theo nội dung: phải chắc chắn hơn mới dừng
        than_trong = dao_thu_tu or khong_link * 2 > da_doc
        can_chuoi = CHUOI_DA_XEM_KHI_DAO if than_trong else CHUOI_DA_XEM
        can_cuon = CUON_TOI_THIEU_KHI_DAO if dao_thu_tu else CUON_TOI_THIEU
        if lan >= can_cuon and chuoi_cu >= can_chuoi:
            ly_do = "đã đọc tới bài của lượt trước"
            break
        if tiep_quan and khong_link * 2 > da_doc and lan >= can_cuon and so_da_biet >= CHUOI_DA_XEM_KHI_DAO:
            ly_do = "đã đọc tới bài của lượt trước"
            break
        if lan >= can_cuon and chuoi_qua_han >= 3:   # bài ghim cũ trên cùng không làm dừng sớm
            ly_do = f"đã lùi đủ {cfg.get('lui_toi_da_gio', 24)} giờ"
            break
        if lan_trong >= 3:
            ly_do = "lỗi đọc trang" if loi_doc >= 3 else "không tải thêm được bài nào"
            break
        if lan >= cuon_toi_da:
            break
        _cuon_nhu_nguoi(page, dung)
        lan += 1

    # Facebook chuyển sang trang xác minh giữa lúc đang cuộn -> báo ngay, không coi là đã đọc xong
    kiem_tra_checkpoint(page)
    # 0 bài: thường do nick chưa tham gia nhóm. Không tính là đã quét, kẻo mất bài mà không biết.
    hoan_tat = loi_doc < 3 and da_doc > 0
    if not da_doc:
        log("  ⚠ Không thấy bài nào — kiểm tra nick này đã tham gia nhóm chưa. Lượt sau sẽ đọc lại.")
    log(f"  Đọc {da_doc} bài ({moi_doc} bài mới), {len(tim_thay)} cần xe"
        + (f", {len(xem_lai)} cần xem lại" if xem_lai else "") + f" — cuộn {lan} lần, dừng vì {ly_do}.")
    if khong_ro_gio:
        log(f"  Nick này lần đầu quét nhóm: chỉ ghi nhớ {khong_ro_gio} bài không rõ giờ đăng, không báo.")
    if ly_do == "đủ số lần cuộn tối đa" and chuoi_cu < can_chuoi:
        log(f"  ⚠ Đã cuộn tối đa {cuon_toi_da} lần mà chưa gặp bài của lượt trước — có thể còn bài cũ hơn"
            " chưa đọc. Nếu hay gặp, tăng 'Cuộn tối đa mỗi nhóm'.")
    return {"tim_thay": tim_thay, "xem_lai": xem_lai, "da_xem_moi": da_xem_moi, "hoan_tat": hoan_tat, "ten": ten,
            "doc_toi_bai_cu": ly_do == "đã đọc tới bài của lượt trước", "so_bai_moi": moi_doc}


def phan_nhom(cfg):
    """{nick: [link nhóm]} — chỉ gồm nick có nhóm. Nhóm nhập ở 2 nick thì nick đứng trước quét."""
    theo_nick = cfg.get("nhom_theo_nick") or {}
    if not any(theo_nick.values()):
        theo_nick = {cfg.get("tai_khoan"): cfg.get("nhom", [])} if cfg.get("tai_khoan") else {}
    kq, da_co = {}, set()
    for nick, ds in theo_nick.items():
        rieng = [l for l in dict.fromkeys(chuan_hoa_link_nhom(n) for n in ds if n.strip()) if l not in da_co]
        da_co.update(rieng)
        if rieng:
            kq[nick] = rieng
    return kq


# Các nick quét song song nhưng ghi chung Excel, da_quet.json, trang_thai_nhom.json
_khoa_luu = threading.Lock()

# Chrome thoát rồi nhưng trình cập nhật GoogleUpdater do nó mở ra còn giữ đường ống vài phút, làm
# context.close() đứng chờ theo. Vì vậy quét xong là tính xong lượt, phần đóng để luồng nền lo.
_luong_nick = {}              # {nick: luồng gần nhất}, có thể còn đang đóng Chrome
CHO_DONG_CHROME_GIAY = 10
TREO_SAU_GIAY = 5 * 60        # không có động tĩnh lâu hơn mức này = treo, không chờ nick đó nữa


class _Nhip:
    """Bọc sự kiện Dừng: luồng quét hỏi is_set() liên tục, nhờ đó biết nó còn chạy hay đã treo."""

    def __init__(self, dung):
        self._dung, self.luc = dung, time.time()

    def is_set(self):
        self.luc = time.time()
        return self._dung.is_set()

    def __getattr__(self, ten):
        return getattr(self._dung, ten)


def _profile_dang_mo(nick):
    """Chrome của nick còn thật sự mở không (file khoá do chính Chrome tạo, thoát là xoá)."""
    d = thu_muc_profile(nick)
    return os.path.islink(os.path.join(d, "SingletonLock")) or os.path.exists(os.path.join(d, "lockfile"))


def quet_mot_luot(cfg, dung, log, chon_loc=False, nick_hong=None, bao_hong=None, bao_treo=None):
    """Quét 1 lượt, các nick chạy đồng thời. Trả về danh sách bài cần xe mới tìm thấy.

    chon_loc=True (quét tự động): nhóm ít bài được quét thưa hơn — xem chong_ban.chon_nhom_den_luot.
    chon_loc=False (bấm quét 1 lượt, /quet): quét tất cả nhóm.
    nick_hong: {nick: lỗi} các nick cần người dùng xử lý. Người gọi giữ qua các lượt để không
    mở lại nick đang bị checkpoint. Chỉ khi MỌI nick đều hỏng mới báo LoiFacebook (dừng tool).
    bao_treo(nick): gọi khi Chrome của 1 nick bị treo, tool không chờ nick đó nữa.
    bao_hong(nick, lỗi): gọi ngay khi 1 nick hỏng mà vẫn còn nick khác chạy được.
    """
    nick_hong = {} if nick_hong is None else nick_hong
    if not cfg.get("tai_khoan") and not any((cfg.get("nhom_theo_nick") or {}).values()):
        raise LoiFacebook("Chưa chọn tài khoản Facebook.")
    phan = phan_nhom(cfg)
    if not phan:
        raise LoiFacebook("Chưa nhập nhóm nào để quét.")

    da_quet = luu_tru.doc_da_quet()
    trang_thai = _doc_trang_thai_nhom()
    viec = {}
    for nick, nhom in phan.items():
        if nick in nick_hong:
            log(f"⏭ Bỏ qua nick {nick} ({len(nhom)} nhóm) vì đang cần xử lý.")
            continue
        if chon_loc:
            nhom, de_sau = chong_ban.chon_nhom_den_luot(nhom, trang_thai, cfg["chu_ky_phut"])
            if de_sau:
                log((f"[{nick}] " if len(phan) > 1 else "")
                    + f"Lượt này quét {len(nhom)} nhóm, để lượt sau {len(de_sau)} nhóm ít bài: "
                    + ", ".join(trang_thai.get(l, {}).get("ten") or l.rsplit("/", 1)[-1] for l in de_sau)[:300])
        if nhom:
            random.shuffle(nhom)   # mỗi lượt vào các nhóm theo thứ tự khác nhau
            viec[nick] = nhom

    so_da_bao = chong_trung.SoDaBao()   # dùng chung: 2 nick thấy cùng 1 khách chỉ nhắn 1 lần
    tat_ca, loi_khac, da_dung = [], {}, []

    for nick in list(viec):
        cu = _luong_nick.get(nick)
        if cu and cu.is_alive() and _profile_dang_mo(nick):
            cu.join(30)
            if cu.is_alive() and _profile_dang_mo(nick):
                log(f"⚠ [{nick}] Chrome của lượt trước vẫn chưa đóng được, bỏ qua nick này lượt này.")
                loi_khac[nick] = RuntimeError("Chrome của lượt trước chưa đóng được")
    nhip = {n: _Nhip(dung) for n in viec}
    xong = {n: threading.Event() for n in viec}

    def chay(nick, nhom):
        ten = f"[{nick}] " if len(phan) > 1 else ""
        log_nick = (lambda m: log(ten + m)) if ten else log

        def ket_qua(loi):
            """Gọi 1 lần khi quét xong (trước khi đóng Chrome), hoặc khi lỗi."""
            if not xong[nick].is_set():
                try:
                    xu_ly(loi)
                finally:
                    xong[nick].set()

        def xu_ly(loi):
            if loi is None:
                return
            try:
                raise loi
            except DungLai:
                da_dung.append(nick)
            except LoiFacebook as e:
                nick_bi_hong(e)
            except Exception as e:
                loi_khac[nick] = e
                if len(viec) > 1:
                    log_nick(f"❌ Lỗi: {e}")

        def nick_bi_hong(e):
            with _khoa_luu:
                nick_hong[nick] = str(e)
                con_nick_khac = any(n not in nick_hong for n in phan)
            if con_nick_khac:
                log_nick(f"❌ {e} Các nick khác vẫn quét tiếp.")
                if bao_hong:
                    bao_hong(nick, str(e))

        try:
            if dung.is_set():
                raise DungLai()   # bấm Dừng trước khi tới lượt mở Chrome của nick này
            _quet_mot_nick(nick, nhom, cfg, nhip[nick], log_nick, da_quet, trang_thai, so_da_bao, tat_ca, ket_qua)
            ket_qua(None)
        except Exception as e:
            ket_qua(e)

    se_chay = [n for n in viec if n not in loi_khac]
    for k, nick in enumerate(se_chay):
        if k:
            dung.wait(5)   # mở lần lượt từng Chrome cho máy đỡ giật
        nhip[nick].luc = time.time()
        _luong_nick[nick] = threading.Thread(target=chay, args=(nick, viec[nick]), daemon=True)
        _luong_nick[nick].start()
    for nick in se_chay:
        while not xong[nick].wait(1):
            if time.time() - nhip[nick].luc > TREO_SAU_GIAY:
                loi_khac[nick] = RuntimeError(f"Chrome của nick {nick} bị treo")
                log(f"⚠ [{nick}] Không có động tĩnh {TREO_SAU_GIAY // 60} phút, coi như treo và không chờ nữa. "
                    "Nhóm chưa đọc xong sẽ được đọc bù.")
                if bao_treo:
                    bao_treo(nick)
                break
    for nick in se_chay:
        if xong[nick].is_set():
            _luong_nick[nick].join(CHO_DONG_CHROME_GIAY)   # thường đóng ngay; lâu hơn thì để luồng nền tự xong

    if da_dung:
        raise DungLai()
    if all(n in nick_hong for n in phan):
        raise LoiFacebook("\n".join((f"[{n}] " if len(phan) > 1 else "") + nick_hong[n] for n in phan))
    if loi_khac and all(n in loi_khac or n in nick_hong for n in viec):
        raise RuntimeError("; ".join((f"[{n}] " if len(phan) > 1 else "") + str(e) for n, e in loi_khac.items()))
    return tat_ca


def _quet_mot_nick(nick, nhom, cfg, dung, log, da_quet, trang_thai, so_da_bao, tat_ca, ket_qua):
    """Mở Chrome của 1 nick và quét lần lượt các nhóm của nick đó (chạy trong luồng riêng).

    Gọi ket_qua(lỗi hoặc None) ngay khi quét xong, TRƯỚC khi đóng Chrome (đóng có thể mất vài phút)."""
    bao = chong_trung.BaoTin(cfg, log, so_da_bao)
    loi_nhom = []
    with sync_playwright() as p:
        context = mo_chrome(p, thu_muc_profile(nick), an=cfg.get("an_trinh_duyet", False))
        try:
            page = lay_trang(context)
            for i, link in enumerate(nhom, 1):
                if dung.is_set():
                    raise DungLai()
                log(f"[{i}/{len(nhom)}] {link}")
                tt = trang_thai.get(link, {})
                moc = datetime.fromtimestamp(tt["lan_thanh_cong"]) if tt.get("lan_thanh_cong") else None
                bat_dau = time.time()
                try:
                    kq = quet_nhom(page, link, cfg, da_quet, moc, dung, log, bao, tiep_quan=tt.get("nick") != nick)
                except (DungLai, LoiFacebook):
                    raise
                except Exception as e:
                    bao.cu_trong_nhom = []
                    # Không cập nhật mốc, không đánh dấu bài -> lượt sau tự đọc bù
                    log(f"  ⚠ Bỏ qua nhóm này do lỗi (lượt sau sẽ đọc bù): {e}")
                    loi_nhom.append(str(e))
                    continue
                # Lưu và báo ngay sau mỗi nhóm. Lưu xong mới đánh dấu "đã xem".
                with _khoa_luu:
                    if (kq["tim_thay"] or kq["xem_lai"]) and _luu_va_bao(kq["tim_thay"], kq["xem_lai"], cfg, log) is False:
                        loi_nhom.append("không ghi được Excel")
                        bao.cu_trong_nhom = []
                        continue   # chưa lưu được thì không đánh dấu đã xem, lượt sau đọc lại
                    if kq["tim_thay"]:
                        tat_ca.extend(b for b in kq["tim_thay"] if not b.get("dang_lai"))
                    da_quet.update(kq["da_xem_moi"])
                    luu_tru.ghi_da_quet(da_quet)
                    if kq["hoan_tat"]:
                        # Mốc = lúc BẮT ĐẦU đọc nhóm: bài đăng trong lúc đang đọc vẫn được lượt sau bắt
                        moi = {"lan_thanh_cong": bat_dau, "ten": kq.get("ten", ""), "nick": nick}
                        toc_do = chong_ban.cap_nhat_toc_do(tt, bat_dau, kq.get("so_bai_moi", len(kq["da_xem_moi"])), kq.get("doc_toi_bai_cu"))
                        if toc_do is not None:
                            moi["toc_do"] = toc_do
                        trang_thai[link] = moi
                        _ghi_trang_thai_nhom(trang_thai)
                    else:
                        loi_nhom.append("không đọc được bài trong nhóm")
                bao.xong_nhom(kq.get("ten", link))
                if i < len(nhom):
                    nghi = chong_ban.nghi_giua_nhom(cfg["nghi_giua_nhom_giay"])
                    if nghi > 30:
                        log(f"  … nghỉ {int(nghi)} giây trước nhóm tiếp theo")
                    _ngu(nghi, dung)
            if loi_nhom and len(loi_nhom) >= len(nhom):
                # Mọi nhóm đều lỗi (thường là mất mạng / Chrome hỏng): báo lên để đếm lỗi liên tiếp
                raise RuntimeError(f"Tất cả {len(nhom)} nhóm đều lỗi — {loi_nhom[-1]}")
            ket_qua(None)
        except Exception as e:
            ket_qua(e)
        finally:
            try:
                context.close()
            except Exception:
                pass


def _luu_va_bao(cac_bai, xem_lai, cfg, log):
    try:
        file = luu_tru.them_vao_excel(cfg["file_excel"], cac_bai, xem_lai)
        if file != cfg["file_excel"]:
            log(f"  ⚠ File Excel đang mở nên đã ghi sang: {file}")
    except Exception as e:
        log(f"  ⚠ Không ghi được Excel: {e} — lượt sau sẽ đọc lại nhóm này.")
        return False
    # Tin nhắn từng bài đã gửi ngay lúc thấy (chong_trung.BaoTin). Ở đây chỉ đưa vào
    # hàng chờ file Telegram — bỏ bài đăng lại và bài "cần xem lại".
    moi_that = [b for b in cac_bai if not b.get("dang_lai")]
    if moi_that and cfg.get("telegram_bat") and cfg.get("telegram_gui_file"):
        gui_dinh_ky.them(moi_that, cfg)
