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
from datetime import datetime

import luu_tru
import thong_bao
from paths import data_path

FILE_HANG_CHO = data_path("cho_gui.json")
THU_MUC_FILE_GUI = data_path("file_gui_telegram")
THU_LAI_SAU_GIAY = 5 * 60   # gửi lỗi thì 5 phút sau thử lại

_khoa = threading.Lock()


def _doc():
    try:
        with open(FILE_HANG_CHO, encoding="utf-8") as f:
            d = json.load(f)
        return {"bai": d.get("bai", []), "lan_gui_cuoi": float(d.get("lan_gui_cuoi", 0))}
    except (OSError, ValueError):
        return {"bai": [], "lan_gui_cuoi": 0.0}


def _ghi(d):
    tam = FILE_HANG_CHO + ".tmp"
    with open(tam, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tam, FILE_HANG_CHO)


def them(cac_bai):
    with _khoa:
        d = _doc()
        if not d["lan_gui_cuoi"]:
            d["lan_gui_cuoi"] = time.time()   # mốc tính 30 phút bắt đầu từ lần đầu có bài
        # Bài mới nhất lên đầu
        d["bai"] = list(cac_bai) + d["bai"]
        _ghi(d)


def _dang_tu(b, tu):
    """Bài đăng từ lúc `tu` trở đi (không rõ giờ đăng thì tính giờ quét). tu=None: lấy hết."""
    return tu is None or luu_tru._khoa_sap_xep(luu_tru._bai_sang_dong(b)) >= tu


def so_bai_cho(tu=None):
    # Không lấy khoá: file được ghi kiểu thay-nguyên-file nên đọc lúc nào cũng an toàn,
    # và lấy khoá thì giao diện bị treo trong lúc đang gửi file (có thể tới 60 giây).
    return sum(1 for b in _doc()["bai"] if _dang_tu(b, tu))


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
    Trả về danh sách bài vừa gửi thành công (không gửi gì / gửi lỗi -> [])."""
    if not (cfg.get("telegram_bat") and cfg.get("telegram_gui_file")):
        return []
    chu_ky = max(5, int(cfg.get("telegram_chu_ky_file_phut", 30))) * 60
    with _khoa:
        d = _doc()
        bay_gio = time.time()
        if not ep and bay_gio - d["lan_gui_cuoi"] < chu_ky:
            return []
        cac_bai = [b for b in d["bai"] if _dang_tu(b, tu)]
        con_lai = [b for b in d["bai"] if not _dang_tu(b, tu)]
        if tu is not None and not cac_bai:
            return []
        if not d["bai"]:
            if ep:
                log("Không có bài mới nào để gửi.")
            d["lan_gui_cuoi"] = bay_gio
            _ghi(d)
            return []
        os.makedirs(THU_MUC_FILE_GUI, exist_ok=True)
        file = os.path.join(THU_MUC_FILE_GUI, f"can_xe_{datetime.now():%Y%m%d_%H%M}.xlsx")
        try:
            luu_tru.tao_file_dot(file, cac_bai)
            ok, loi = thong_bao.gui_file_telegram(cfg["telegram_token"], cfg["telegram_chat_id"], file, _chu_thich(cac_bai))
        except Exception as e:
            ok, loi = False, str(e)
        if ok:
            log(f"📤 Đã gửi file Excel {len(cac_bai)} bài mới qua Telegram.")
            d = {"bai": con_lai, "lan_gui_cuoi": bay_gio}
        elif tu is not None:
            # Gọi tay theo khoảng giờ: không hẹn gửi lại, kẻo 5 phút sau tự gửi cả hàng chờ
            log(f"⚠ Gửi file Telegram lỗi: {loi}")
        else:
            log(f"⚠ Gửi file Telegram lỗi: {loi} — sẽ thử lại sau 5 phút.")
            d["lan_gui_cuoi"] = bay_gio - chu_ky + THU_LAI_SAU_GIAY
        _ghi(d)
        try:
            os.remove(file)
        except OSError:
            pass
        return cac_bai if ok else []
