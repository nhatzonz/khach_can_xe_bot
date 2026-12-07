"""
Gom bài mới vào hàng chờ, cứ mỗi N phút (mặc định 30) gửi 1 file Excel chỉ
chứa các bài đó qua Telegram. Không có bài mới thì không gửi.

Hàng chờ lưu ra file cho_gui.json: tắt tool giữa chừng cũng không mất bài
chưa gửi, mở lại là gửi bù.
"""
import html
import json
import os
import threading
import time
from collections import Counter
from datetime import datetime, timedelta

import luu_tru
import nhom_phu
import thong_bao
from paths import data_path

FILE_HANG_CHO = data_path("cho_gui.json")
THU_MUC_FILE_GUI = data_path("file_gui_telegram")
THU_LAI_SAU_GIAY = 5 * 60   # gửi lỗi thì 5 phút sau thử lại
LAY_KHACH_CU_GIO = 24       # nhóm phụ mới tạo: đưa sẵn khách trong 24 giờ qua vào hàng chờ

# Mỗi hàng chờ (nhóm chính, từng nhóm phụ) 1 file + 1 khoá riêng: nhóm này gửi file
# (có thể tới 60 giây) không làm nhóm khác phải chờ.
_khoa_tao = threading.Lock()
_khoa_file = {}


def _file(ma=None):
    return FILE_HANG_CHO if not ma else data_path(f"cho_gui_{ma}.json")


def _ma(cfg):
    n = nhom_phu.cua(cfg or {})
    return n["ma"] if n else None


def _khoa(ma=None):
    with _khoa_tao:
        return _khoa_file.setdefault(ma, threading.Lock())


def _doc(ma=None):
    try:
        with open(_file(ma), encoding="utf-8") as f:
            d = json.load(f)
        return {"bai": d.get("bai", []), "lan_gui_cuoi": float(d.get("lan_gui_cuoi", 0))}
    except (OSError, ValueError):
        return {"bai": [], "lan_gui_cuoi": 0.0}


def _ghi(d, ma=None):
    tam = _file(ma) + ".tmp"
    with open(tam, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tam, _file(ma))


def _khoa_bai(b):
    return luu_tru.khoa_dong(luu_tru._bai_sang_dong(b))


def khoi_tao_nhom_phu(cfg, nhom):
    """Lần đầu thấy nhóm phụ: tạo hàng chờ, đưa sẵn khách 24 giờ qua thuộc tuyến của nhóm
    (để /file 24h ở nhóm mới vẫn lấy được khách cũ). Đã có hàng chờ thì không làm gì."""
    ma = nhom["ma"]
    if os.path.exists(_file(ma)):
        return
    with _khoa(ma):
        if os.path.exists(_file(ma)):
            return
        tu = datetime.now() - timedelta(hours=LAY_KHACH_CU_GIO)
        dong = [d for d in luu_tru.doc_tat_ca(cfg.get("file_excel", ""))
                if nhom_phu.khop_dong(nhom, d) and not luu_tru.la_dang_lai(d) and luu_tru._khoa_sap_xep(d) >= tu]
        _ghi({"bai": [luu_tru.dong_sang_bai(d) for d in dong], "lan_gui_cuoi": time.time()}, ma)


def them(cac_bai, cfg=None):
    """Đưa bài mới vào hàng chờ nhóm chính, và vào hàng chờ của các nhóm phụ có tỉnh khớp."""
    cac_bai = list(cac_bai)
    with _khoa():
        d = _doc()
        if not d["lan_gui_cuoi"]:
            d["lan_gui_cuoi"] = time.time()   # mốc tính 30 phút bắt đầu từ lần đầu có bài
        # Bài mới nhất lên đầu
        d["bai"] = cac_bai + d["bai"]
        _ghi(d)
    for n in nhom_phu.danh_sach(cfg or {}):
        rieng = [b for b in cac_bai if nhom_phu.khop_bai(n, b)]
        if not rieng:
            continue
        khoi_tao_nhom_phu(cfg, n)
        with _khoa(n["ma"]):
            d = _doc(n["ma"])
            co = {_khoa_bai(b) for b in d["bai"]}   # vừa lấy khách cũ từ Excel thì không thêm trùng
            d["bai"] = [b for b in rieng if _khoa_bai(b) not in co] + d["bai"]
            _ghi(d, n["ma"])


def _dang_tu(b, tu):
    """Bài đăng từ lúc `tu` trở đi (không rõ giờ đăng thì tính giờ quét). tu=None: lấy hết."""
    return tu is None or luu_tru._khoa_sap_xep(luu_tru._bai_sang_dong(b)) >= tu


def _bai_cua(d, cfg):
    """Bài trong hàng chờ còn thuộc tuyến của nhóm (người dùng có thể đã bỏ bớt tỉnh)."""
    n = nhom_phu.cua(cfg or {})
    return d["bai"] if not n else [b for b in d["bai"] if nhom_phu.khop_bai(n, b)]


def so_bai_cho(tu=None, cfg=None):
    # Không lấy khoá: file được ghi kiểu thay-nguyên-file nên đọc lúc nào cũng an toàn,
    # và lấy khoá thì giao diện bị treo trong lúc đang gửi file (có thể tới 60 giây).
    return sum(1 for b in _bai_cua(_doc(_ma(cfg)), cfg) if _dang_tu(b, tu))


def _chu_thich(cac_bai):
    gio = [luu_tru._ra_gio(b.get("thoi_diem")) for b in cac_bai]
    gio = [g for g in gio if g]
    tu = min(gio).strftime("%H:%M") if gio else "?"
    den = datetime.now().strftime("%H:%M")
    dong = [f"🚚 <b>{len(cac_bai)} khách cần xe mới</b> ({tu}–{den})"]
    tuyen = Counter(f"{b.get('tinh_di') or '?'} → {b.get('tinh_den') or '?'}"
                    for b in cac_bai if b.get("tinh_di") or b.get("tinh_den"))
    for t, n in tuyen.most_common(6):
        dong.append(f"• {html.escape(t)}: {n}")
    co_sdt = sum(1 for b in cac_bai if b.get("sdt"))
    dong.append(f"📞 {co_sdt}/{len(cac_bai)} bài có SĐT")
    return "\n".join(dong)


def gui_neu_den_gio(cfg, log, ep=False, tu=None):
    """Gọi định kỳ (mỗi ~30 giây). `ep=True`: gửi ngay không chờ đủ chu kỳ.
    `tu` (lệnh /file 2h): chỉ gửi bài đăng từ lúc đó, bài cũ hơn vẫn nằm lại hàng chờ.
    cfg của nhóm phụ (nhom_phu.cfg_cho) thì dùng hàng chờ và Chat ID của nhóm phụ đó.
    Trả về danh sách bài vừa gửi thành công (không gửi gì / gửi lỗi -> [])."""
    if not (cfg.get("telegram_bat") and cfg.get("telegram_gui_file")):
        return []
    if not (cfg.get("telegram_token") and cfg.get("telegram_chat_id")):
        return []
    ma = _ma(cfg)
    if ma:
        khoi_tao_nhom_phu(cfg, nhom_phu.cua(cfg))
    chu_ky = max(5, int(cfg.get("telegram_chu_ky_file_phut", 30))) * 60
    with _khoa(ma):
        d = _doc(ma)
        bay_gio = time.time()
        if not ep and bay_gio - d["lan_gui_cuoi"] < chu_ky:
            return []
        d["bai"] = _bai_cua(d, cfg)
        cac_bai = [b for b in d["bai"] if _dang_tu(b, tu)]
        con_lai = [b for b in d["bai"] if not _dang_tu(b, tu)]
        if tu is not None and not cac_bai:
            return []
        if not d["bai"]:
            if ep:
                log("Không có bài mới nào để gửi.")
            d["lan_gui_cuoi"] = bay_gio
            _ghi(d, ma)
            return []
        os.makedirs(THU_MUC_FILE_GUI, exist_ok=True)
        file = os.path.join(THU_MUC_FILE_GUI, f"can_xe_{datetime.now():%Y%m%d_%H%M}" + (f"_{ma}" if ma else "") + ".xlsx")
        ten = f" (nhóm {nhom_phu.cua(cfg).get('ten') or ma})" if ma else ""
        try:
            luu_tru.tao_file_dot(file, cac_bai)
            ok, loi = thong_bao.gui_file_telegram(cfg["telegram_token"], cfg["telegram_chat_id"], file, _chu_thich(cac_bai))
        except Exception as e:
            ok, loi = False, str(e)
        if ok:
            log(f"📤 Đã gửi file Excel {len(cac_bai)} bài mới qua Telegram{ten}.")
            d = {"bai": con_lai, "lan_gui_cuoi": bay_gio}
        elif tu is not None:
            # Gọi tay theo khoảng giờ: không hẹn gửi lại, kẻo 5 phút sau tự gửi cả hàng chờ
            log(f"⚠ Gửi file Telegram lỗi{ten}: {loi}")
        else:
            log(f"⚠ Gửi file Telegram lỗi{ten}: {loi} — sẽ thử lại sau 5 phút.")
            d["lan_gui_cuoi"] = bay_gio - chu_ky + THU_LAI_SAU_GIAY
        _ghi(d, ma)
        try:
            os.remove(file)
        except OSError:
            pass
        return cac_bai if ok else []


def gui_tat_ca_neu_den_gio(cfg, log):
    """Vòng gửi định kỳ: nhóm chính rồi từng nhóm phụ (nhóm phụ mới thì tạo sẵn hàng chờ)."""
    try:
        gui_neu_den_gio(cfg, log)
    except Exception as e:
        log(f"⚠ Lỗi gửi file định kỳ: {e}")
    for n in nhom_phu.danh_sach(cfg):
        try:
            gui_neu_den_gio(nhom_phu.cfg_cho(cfg, n), log)
        except Exception as e:
            log(f"⚠ Lỗi gửi file định kỳ (nhóm {n.get('ten')}): {e}")
