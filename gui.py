"""
Cửa sổ tool quét nhóm Facebook tìm khách cần xe.

Giao diện là trang HTML trong thư mục giao_dien/ hiển thị bằng pywebview (cửa sổ app
thật, không phải trình duyệt). Trang chỉ hiển thị; mọi việc do DieuKhien (dieu_khien.py)
làm. Trang gọi các hàm của lớp Api dưới đây và hỏi trạng thái mỗi giây.
"""
import html
import os
import sys
import threading
from datetime import datetime

import webview

import dieu_khien
import nhom_phu
import paths
import thong_bao
import tu_khoi_dong
from dieu_khien import ghi_nhat_ky, mo_file

THU_MUC_GIAO_DIEN = os.path.join(paths.BUNDLE_DIR, "giao_dien")


def _kq(ok, loi=""):
    return {"ok": bool(ok), "loi": loi or ""}


class Api:
    """Các hàm trang HTML gọi được (window.pywebview.api.<tên>). Tên bắt đầu bằng _ thì trang không thấy."""

    def __init__(self, dk):
        self._dk = dk
        self._cua_so = None
        self._cho_dong = False   # đã đồng ý thoát: lần đóng cửa sổ tiếp theo không hỏi nữa

    def khoi_tao(self):
        return {"cai_dat": self._dk.du_lieu_cai_dat(), "nick": self._dk.danh_sach_nick()}

    def tom_tat(self, sau_log=0, sau_tb=0):
        return self._dk.tom_tat(int(sau_log or 0), int(sau_tb or 0))

    # ---- cài đặt ----
    def luu(self, d):
        return _kq(*self._dk.luu(d))

    def nhap(self, d):
        """Cài đặt đang sửa chưa bấm Lưu: giữ lại để lúc bắt đầu quét / đóng tool vẫn dùng được."""
        self._dk.ban_nhap = d
        return True

    def doi_tu_khoi_dong(self, bat):
        return _kq(*self._dk.doi_tu_khoi_dong(bool(bat)))

    def doi_tu_quet(self, bat):
        return _kq(*self._dk.doi_tu_quet_khi_mo(bool(bat)))

    def ma_moi(self):
        return nhom_phu.ma_moi()

    # ---- quét ----
    def bat_dau(self, tu_dong):
        return _kq(*self._dk.bat_dau(bool(tu_dong)))

    def dung(self):
        return self._dk.bam_dung()

    # ---- nick ----
    def them_nick(self, ten):
        ok, kq = self._dk.them_nick(ten)
        return {"ok": ok, "loi": "" if ok else kq, "ten": kq if ok else ""}

    def dang_nhap(self, ten):
        return _kq(*self._dk.dang_nhap(ten))

    def xong_dang_nhap(self):
        self._dk.xong_dang_nhap.set()
        return True

    # ---- file ----
    def mo_excel(self, duong_dan=""):
        f = (duong_dan or "").strip() or self._dk.cfg.get("file_excel", "")
        if f and os.path.exists(f):
            mo_file(f)
            return _kq(True)
        return _kq(False, "Chưa có kết quả nào được lưu.")

    def chon_excel(self, hien_tai=""):
        kq = self._cua_so.create_file_dialog(
            webview.FileDialog.SAVE, directory=os.path.dirname(hien_tai or "") or paths.DATA_DIR,
            save_filename=os.path.basename(hien_tai or "") or "ket_qua_can_xe.xlsx", file_types=("Excel (*.xlsx)",))
        if not kq:
            return ""
        f = kq if isinstance(kq, str) else kq[0]
        return f if f.lower().endswith(".xlsx") else f + ".xlsx"

    def mo_nhat_ky(self):
        if os.path.exists(dieu_khien.FILE_NHAT_KY):
            mo_file(dieu_khien.FILE_NHAT_KY)
        return True

    # ---- Telegram ----
    def tim_chat(self, token):
        cid, ten, loi = self._dk.tim_chat_moi(token)
        return {"chat_id": cid or "", "ten": ten or "", "loi": loi or ""}

    def da_dung_chat(self, chat_id):
        self._dk.da_dung_chat(chat_id)
        return True

    def gui_thu(self, token, chat_id):
        return _kq(*thong_bao.gui_telegram(token, chat_id, "✅ Tool quét nhóm cần xe đã kết nối Telegram thành công."))

    def gui_thu_nhom(self, token, nhom):
        nd = (f"✅ Nhóm <b>{html.escape(nhom.get('ten') or '')}</b> đã kết nối tool.\n"
              f"Nhận khách {html.escape(nhom_phu.mo_ta_day_du(nhom))}\nGõ /lenh để xem các lệnh.")
        return _kq(*thong_bao.gui_telegram(token or self._dk.cfg.get("telegram_token"), nhom.get("chat_id"), nd))

    def gui_file_ngay(self):
        return _kq(*self._dk.gui_file_ngay())

    # ---- thoát ----
    def thoat(self):
        """Người dùng đồng ý thoát khi đang quét (hộp hỏi trên trang): dừng gọn rồi đóng cửa sổ."""
        threading.Thread(target=self._thoat_that, daemon=True).start()
        return True

    def _thoat_that(self):
        self._dk.dong()
        self._cho_dong = True
        self._cua_so.destroy()


def _khi_dong(api):
    """Bấm nút đóng cửa sổ. Đang quét thì KHÔNG đóng mà hỏi lại bằng hộp hỏi trên trang
    (hộp thoại hệ thống gọi từ đây làm treo cửa sổ trên macOS); đồng ý thì Api.thoat lo phần còn lại."""
    dk = api._dk
    if api._cho_dong:
        return True
    if dk.dang_chay() and not dk.dang_dang_nhap:
        threading.Thread(target=lambda: api._cua_so.evaluate_js("hoiThoat()"), daemon=True).start()
        return False
    dk.dong()
    return True


FILE_LOGO = os.path.join(paths.BUNDLE_DIR, "logo_app.png")


def _dat_logo_dock():
    """macOS: icon trên Dock / ⌘Tab là logo của tool thay vì icon Python. Thiếu file hay lỗi thì bỏ qua."""
    if sys.platform != "darwin" or not os.path.exists(FILE_LOGO):
        return
    try:
        from AppKit import NSApplication, NSImage
        anh = NSImage.alloc().initWithContentsOfFile_(FILE_LOGO)
        if anh:
            NSApplication.sharedApplication().setApplicationIconImage_(anh)
    except Exception:
        pass


def chay():
    _dat_logo_dock()
    dk = dieu_khien.DieuKhien()
    api = Api(dk)
    cua_so = webview.create_window(
        "Khách cần xe — Quét nhóm Facebook", url=os.path.join(THU_MUC_GIAO_DIEN, "index.html"), js_api=api,
        width=1320, height=860, min_size=(1040, 680), background_color="#F5F8FC", text_select=True)
    api._cua_so = cua_so
    cua_so.events.closing += lambda: _khi_dong(api)

    def dua_len_truoc():
        try:
            cua_so.restore()
            cua_so.show()
        except Exception:
            pass
    dk.khi_dang_nhap_xong = dua_len_truoc
    # Bot Telegram, gửi file định kỳ, tự quét khi mở... chạy khi cửa sổ đã hiện
    webview.start(dk.khoi_dong, debug="--debug" in sys.argv,
                  icon=FILE_LOGO if os.path.exists(FILE_LOGO) else None)


def _bao_dang_mo():
    """Đã có 1 bản tool đang mở: báo ngắn gọn rồi thoát."""
    try:
        import tkinter as tk
        from tkinter import messagebox
        goc = tk.Tk()
        goc.withdraw()
        messagebox.showinfo("Tool đang mở", "Tool quét nhóm đang chạy rồi (có thể đang ẩn sau cửa sổ khác).")
        goc.destroy()
    except Exception:
        print("Tool quét nhóm đang chạy rồi.")


if __name__ == "__main__":
    if not tu_khoi_dong.giu_khoa_mot_ban():
        # 2 bản cùng chạy sẽ tranh nhau Chrome, Excel, Telegram
        if tu_khoi_dong.CO_TU_DONG not in sys.argv:
            _bao_dang_mo()
        sys.exit(0)
    ghi_nhat_ky(f"[{datetime.now():%H:%M:%S}] ===== Mở tool"
                + (" (tự mở khi bật máy)" if tu_khoi_dong.CO_TU_DONG in sys.argv else "") + " =====")
    chay()
