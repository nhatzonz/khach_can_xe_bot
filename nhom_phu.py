"""
Nhóm Telegram phụ theo tuyến.

Mỗi nhóm phụ là 1 "vùng dữ liệu" riêng, lọc theo 1 trong 2 cách:
  - "hoac" (mặc định): nhận khách có tỉnh đi HOẶC tỉnh đến nằm trong `tinh`.
  - "tuyen": tỉnh đi phải thuộc `tinh_di` VÀ tỉnh đến thuộc `tinh_den`
    (danh sách trống = chiều đó không lọc; bài không đọc được tỉnh đến vẫn nhận). Nhóm phụ nhận tin từng bài, file, và dùng các
lệnh xem dữ liệu (/file, /homnay, /tuyen...) y như nhóm chính nhưng chỉ trên dữ
liệu của mình. Nhóm chính vẫn nhận tất cả như cũ.

Cấu hình: cfg["telegram_nhom_phu"] = [
    {"ma": "a1b2c3", "ten": "Đà Nẵng", "chat_id": "-100...", "tinh": ["Đà Nẵng"],
     "che_do": "hoac", "tinh_di": [], "tinh_den": [], "nguoi_ra_lenh": "123, 456", "bat": True}, ...]
`ma` cố định suốt đời nhóm (đặt tên file hàng chờ / sổ đã xem), không đổi khi sửa Chat ID.
"""
import re
import uuid

import loc_bai
import thong_bao

TAT_CA_TINH = list(loc_bai._TINH)

# Lệnh nhóm phụ được dùng. Lệnh điều khiển cả tool (/quet, /batdau, /dung, /cauhinh)
# chỉ dùng ở nhóm chính, để người ở nhóm phụ không tắt được việc quét của cả hệ thống.
LENH_NHOM_PHU = {"lenh", "start", "help", "id", "trangthai", "file", "homnay", "tuyen"}


def ma_moi():
    return uuid.uuid4().hex[:8]


def theo_tuyen(nhom):
    return (nhom or {}).get("che_do") == "tuyen"


def co_vung(nhom):
    """Nhóm đã chọn tỉnh để lọc chưa."""
    return bool(nhom.get("tinh_di") or nhom.get("tinh_den")) if theo_tuyen(nhom) else bool(nhom.get("tinh"))


def danh_sach(cfg):
    """Các nhóm phụ đang bật, đủ Chat ID và đã chọn tỉnh."""
    return [n for n in (cfg.get("telegram_nhom_phu") or [])
            if n.get("bat", True) and thong_bao.lam_sach(n.get("chat_id")) and co_vung(n) and n.get("ma")]


def khop(nhom, tinh_di, tinh_den):
    if theo_tuyen(nhom):
        ds_di, ds_den = set(nhom.get("tinh_di") or []), set(nhom.get("tinh_den") or [])
        if ds_di and tinh_di not in ds_di:
            return False
        # Không đọc được tỉnh đến (khách chỉ ghi nơi đi) vẫn nhận, để khỏi sót khách
        return not ds_den or not tinh_den or tinh_den in ds_den
    ds = set(nhom.get("tinh") or [])
    return bool((tinh_di and tinh_di in ds) or (tinh_den and tinh_den in ds))


def trong_vung(nhom, tinh):
    """Tỉnh có nằm trong các tỉnh nhóm đang lọc không (dùng cho /tuyen)."""
    if theo_tuyen(nhom):
        return tinh in (nhom.get("tinh_di") or []) or tinh in (nhom.get("tinh_den") or [])
    return tinh in (nhom.get("tinh") or [])


def khop_bai(nhom, b):
    """`b`: bài lúc quét (khoá tinh_di / tinh_den)."""
    return khop(nhom, b.get("tinh_di"), b.get("tinh_den"))


def khop_dong(nhom, d):
    """`d`: 1 dòng đọc từ Excel (khoá 'Tỉnh đi' / 'Tỉnh đến')."""
    return khop(nhom, d.get("Tỉnh đi"), d.get("Tỉnh đến"))


def nhom_cua_bai(cfg, b):
    return [n for n in danh_sach(cfg) if khop_bai(n, b)]


def theo_chat(cfg, chat_id):
    chat_id = thong_bao.lam_sach(chat_id)
    for n in danh_sach(cfg):
        if thong_bao.lam_sach(n["chat_id"]) == chat_id:
            return n
    return None


def cfg_cho(cfg, nhom):
    """Cấu hình nhìn từ nhóm phụ: mọi chỗ gửi theo cfg['telegram_chat_id'] sẽ gửi về nhóm này."""
    return dict(cfg, telegram_chat_id=thong_bao.lam_sach(nhom["chat_id"]), _nhom_phu=nhom)


def cua(cfg):
    """Nhóm phụ mà cfg này đang đại diện (None = nhóm chính)."""
    return cfg.get("_nhom_phu")


def duoc_ra_lenh(nhom, id_nguoi):
    """Nhóm phụ: CHỈ ID trong danh sách mới được ra lệnh (trống = không ai, mọi người chỉ xem)."""
    return str(id_nguoi) in re.findall(r"\d+", str(nhom.get("nguoi_ra_lenh") or ""))


def _gon(ds, toi_da):
    ds = list(ds or [])
    return ", ".join(ds[:toi_da]) + (f" +{len(ds) - toi_da}" if len(ds) > toi_da else "")


def mo_ta_tinh(nhom, toi_da=6):
    """Mô tả ngắn vùng của nhóm, đã kèm chữ đi/đến: 'đi/đến Đà Nẵng' hoặc 'đi từ A, B → đến C +30'."""
    if theo_tuyen(nhom):
        di = f"đi từ {_gon(nhom.get('tinh_di'), toi_da)}" if nhom.get("tinh_di") else "đi từ mọi tỉnh"
        den = f"đến {_gon(nhom.get('tinh_den'), toi_da)}" if nhom.get("tinh_den") else "đến mọi tỉnh"
        return f"{di} → {den}"
    return f"đi/đến {_gon(nhom.get('tinh'), toi_da)}"


def mo_ta_day_du(nhom):
    """Như mo_ta_tinh nhưng liệt kê đủ mọi tỉnh."""
    return mo_ta_tinh(nhom, toi_da=1000)
