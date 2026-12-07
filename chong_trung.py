"""
Quyết định bài nào được nhắn Telegram, và nhận ra bài ĐĂNG LẠI.

Khách hay đăng 1 nhu cầu nhiều lần, và đăng ở nhiều nhóm. Trên Facebook mỗi lần
đăng là 1 bài riêng, nên nếu chỉ chống trùng theo bài thì bot nhắn 3 lần cho
cùng 1 khách. Ở đây nhận diện theo "chữ ký" của nhu cầu:
    cùng SĐT + cùng tỉnh đi + cùng tỉnh đến   (không có SĐT: so theo nội dung)
trong vòng 24 giờ -> coi là đăng lại: KHÔNG nhắn, nhưng vẫn ghi Excel kèm chú thích.

Lưu ra da_bao.json để tắt tool mở lại vẫn nhớ.
"""
import hashlib
import html
import json
import os
import re
import threading
import time
from datetime import datetime, timedelta

import loc_bai
import luu_tru
import nhom_phu
import thong_bao
from paths import data_path

FILE_DA_BAO = data_path("da_bao.json")
CUA_SO_TRUNG_GIO = 24          # đăng lại trong 24 giờ thì không nhắn lại
NHAN_NGAY_NEU_MOI_HON_GIO = 2  # đọc bù: chỉ nhắn từng tin cho bài đăng trong 2 giờ gần nhất

_khoa = threading.Lock()


def ky_hieu(bai):
    """Chữ ký nhu cầu của khách, dùng để nhận ra bài đăng lại."""
    sdt = ",".join(sorted(s.strip() for s in str(bai.get("sdt") or "").split(",") if s.strip()))
    tuyen = f"{bai.get('tinh_di') or ''}>{bai.get('tinh_den') or ''}"
    if sdt and tuyen != ">":
        goc = f"sdt:{sdt}|{tuyen}"
    else:
        # Không đủ SĐT + tuyến: so theo nội dung (bỏ dấu, bỏ khoảng trắng, bỏ phần chữ trong ảnh)
        nd = re.sub(r"\[Chữ trong ảnh\].*", "", bai.get("noi_dung") or "", flags=re.S)
        nd = re.sub(r"[^a-z0-9]", "", loc_bai.bo_dau(nd))[:200]
        goc = f"sdt:{sdt}|nd:{nd}"
    return hashlib.sha1(goc.encode()).hexdigest()


class SoDaBao:
    """Sổ ghi: bài nào đã được nhắn, chữ ký nào đã được nhắn lúc nào."""

    def __init__(self):
        self.bai, self.chu_ky = {}, {}
        try:
            with open(FILE_DA_BAO, encoding="utf-8") as f:
                d = json.load(f)
            self.bai, self.chu_ky = d.get("bai", {}), d.get("chu_ky", {})
        except (OSError, ValueError):
            pass
        han = time.time() - 3 * 86400
        self.bai = {k: v for k, v in self.bai.items() if v >= han}
        self.chu_ky = {k: v for k, v in self.chu_ky.items() if v.get("luc", 0) >= han}

    def ghi(self):
        tam = FILE_DA_BAO + ".tmp"
        with open(tam, "w", encoding="utf-8") as f:
            json.dump({"bai": self.bai, "chu_ky": self.chu_ky}, f, ensure_ascii=False)
        os.replace(tam, FILE_DA_BAO)


class BaoTin:
    """Gắn với 1 lượt quét. quet_nhom gọi `thay(bai)` NGAY khi thấy 1 khách cần xe."""

    def __init__(self, cfg, log, so=None):
        self.cfg, self.log = cfg, log
        self.so = so or SoDaBao()    # nhiều nick quét cùng lúc thì dùng chung 1 sổ
        self.cu_trong_nhom = []      # khách cũ hơn 2 giờ (đọc bù) của nhóm đang quét
        self.so_dang_lai = 0

    def _bat_tin(self):
        c = self.cfg
        return bool(c.get("telegram_bat") and c.get("telegram_tin_tung_bai") and c.get("telegram_token"))

    def _duoc_nhan(self):
        return self._bat_tin() and bool(self.cfg.get("telegram_chat_id"))

    def _cac_chat(self, bai):
        """Chat nhận tin của bài: nhóm chính + các nhóm phụ có tỉnh khớp."""
        ds = [self.cfg["telegram_chat_id"]] if self._duoc_nhan() else []
        if self._bat_tin():
            ds += [n["chat_id"] for n in nhom_phu.nhom_cua_bai(self.cfg, bai)]
        return list(dict.fromkeys(thong_bao.lam_sach(c) for c in ds))

    def thay(self, bai):
        """Quyết định cho 1 khách mới thấy. Gắn thêm vào `bai`:
             dang_lai = "HH:MM dd/mm" nếu là bài đăng lại (không nhắn, không đưa vào file Telegram)
        """
        with _khoa:
            bay_gio = time.time()
            khoa = bai.get("khoa", "")
            # Khoá "h:" (bài không có link) chỉ là đoán theo nội dung, quá 24 giờ thì coi là nhu cầu mới
            if khoa in self.so.bai and (not khoa.startswith("h:")
                                        or bay_gio - self.so.bai[khoa] < CUA_SO_TRUNG_GIO * 3600):
                return   # chính bài này đã nhắn ở lượt trước (lượt đó lỗi giữa chừng) -> không nhắn lại
            ck = ky_hieu(bai)
            cu = self.so.chu_ky.get(ck)
            if cu and bay_gio - cu["luc"] < CUA_SO_TRUNG_GIO * 3600 and cu.get("khoa") != khoa:
                bai["dang_lai"] = datetime.fromtimestamp(cu["luc"]).strftime("%H:%M %d/%m")
                self.so_dang_lai += 1
                self.log(f"    ↺ đăng lại (đã báo lúc {bai['dang_lai']}) — không nhắn lại")
                return
            self.so.chu_ky[ck] = {"luc": bay_gio, "khoa": khoa}
            if khoa:
                self.so.bai[khoa] = bay_gio
            self.so.ghi()

        if not self._bat_tin():
            return
        luc_dang = luu_tru._ra_gio(bai.get("thoi_gian_dang"))
        if luc_dang and datetime.now() - luc_dang > timedelta(hours=NHAN_NGAY_NEU_MOI_HON_GIO):
            self.cu_trong_nhom.append(bai)   # đọc bù bài cũ: gộp thành 1 tin tóm tắt cuối nhóm
            return
        nd = thong_bao.soan_tin(bai)
        for chat in self._cac_chat(bai):
            thong_bao.xep_hang_tin(self.cfg["telegram_token"], chat, nd, self.log)

    def xong_nhom(self, ten_nhom):
        """Gửi 1 tin tóm tắt cho các khách cũ (đọc bù) của nhóm vừa quét — nhóm chính nhận đủ,
        mỗi nhóm phụ nhận tóm tắt riêng phần khách thuộc tuyến của mình."""
        ds, self.cu_trong_nhom = self.cu_trong_nhom, []
        if not ds or not self._bat_tin():
            return
        if self._duoc_nhan():
            self._gui_tom_tat(self.cfg["telegram_chat_id"], ds, ten_nhom)
        for n in nhom_phu.danh_sach(self.cfg):
            rieng = [b for b in ds if nhom_phu.khop_bai(n, b)]
            if rieng and thong_bao.lam_sach(n["chat_id"]) != thong_bao.lam_sach(self.cfg.get("telegram_chat_id")):
                self._gui_tom_tat(n["chat_id"], rieng, ten_nhom)

    def _gui_tom_tat(self, chat, ds, ten_nhom):
        gio = sorted(g for g in (luu_tru._ra_gio(b.get("thoi_gian_dang")) for b in ds) if g)
        tu = f"{(datetime.now() - gio[0]).total_seconds() / 3600:.0f}" if gio else "?"
        den = f"{(datetime.now() - gio[-1]).total_seconds() / 3600:.0f}" if gio else "?"
        co_sdt = sum(1 for b in ds if b.get("sdt"))
        nd = (f"📋 <b>Đọc bù {len(ds)} khách cũ</b> ở nhóm {html.escape(ten_nhom)}\n"
              f"Đăng khoảng {den}–{tu} giờ trước, {co_sdt} khách có SĐT.\n"
              "Không nhắn từng tin để tránh tràn — xem đủ trong file Excel gửi kèm theo chu kỳ, hoặc gõ /homnay.")
        thong_bao.xep_hang_tin(self.cfg["telegram_token"], chat, nd, self.log)
