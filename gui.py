"""Giao diện tool quét nhóm Facebook tìm khách cần xe vận tải."""
import html
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from datetime import datetime, timedelta
from tkinter import filedialog, messagebox, simpledialog, ttk
from tkinter.scrolledtext import ScrolledText

import bot_lenh
import cau_hinh
import chong_ban
import giu_may_thuc
import luu_tru
import paths
import gui_dinh_ky
import quet_fb
import thong_bao
import tu_khoi_dong


_khoa_nhat_ky = threading.Lock()
FILE_NHAT_KY = paths.data_path("nhat_ky.log")


def ghi_nhat_ky(dong):
    """In log ra terminal và ghi vào nhat_ky.log (để xem lại khi chạy 24/7).

    File quá 2 MB thì đổi tên thành nhat_ky.log.1 (giữ 1 bản cũ) rồi ghi file mới.
    """
    with _khoa_nhat_ky:
        try:
            # Xoá dòng trạng thái đang hiện ở cuối terminal trước khi in log
            print(_XOA_DONG + dong, flush=True)
            if _trang_thai_cuoi[0]:
                sys.stdout.write("⏱ " + _trang_thai_cuoi[0])
                sys.stdout.flush()
        except Exception:
            pass   # bản đóng gói không có cửa sổ dòng lệnh
        try:
            if os.path.exists(FILE_NHAT_KY) and os.path.getsize(FILE_NHAT_KY) > 2 * 1024 * 1024:
                os.replace(FILE_NHAT_KY, FILE_NHAT_KY + ".1")
            with open(FILE_NHAT_KY, "a", encoding="utf-8") as f:
                f.write(f"{datetime.now():%Y-%m-%d} {dong}\n")
        except Exception:
            pass


def _co_terminal():
    try:
        return sys.stdout is not None and sys.stdout.isatty()
    except Exception:
        return False


_XOA_DONG = ("\r" + " " * 100 + "\r" if sys.platform == "win32" else "\r\033[K") if _co_terminal() else ""
_trang_thai_cuoi = [""]


def hien_trang_thai_terminal(chu):
    """Dòng trạng thái ở cuối terminal, tự cập nhật tại chỗ (không in thêm dòng mới)."""
    if not _co_terminal():
        return
    with _khoa_nhat_ky:
        _trang_thai_cuoi[0] = chu
        try:
            sys.stdout.write(_XOA_DONG + "⏱ " + chu)
            sys.stdout.flush()
        except Exception:
            pass


def mo_file(duong_dan):
    if sys.platform == "win32":
        os.startfile(duong_dan)  # noqa
    elif sys.platform == "darwin":
        subprocess.Popen(["open", duong_dan])
    else:
        subprocess.Popen(["xdg-open", duong_dan])


class UngDung(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Quét nhóm Facebook — Tìm khách cần xe")
        self.geometry("900x680")
        self.minsize(760, 560)
        self._dat_logo()
        self.cfg = cau_hinh.doc()
        self.hang_log = queue.Queue()
        self.hang_ui = queue.Queue()   # việc giao diện do luồng phụ nhờ luồng chính làm
        self.dung = threading.Event()
        self.xong_dang_nhap = threading.Event()
        self.quet_ngay = threading.Event()   # lệnh /quet: bỏ qua thời gian chờ, quét luôn
        self.luong = None
        # Trạng thái để trả lời lệnh /trangthai
        self.che_do = "nghi"           # nghi | dang_quet | cho | nghi_dem
        self.tu_dong_dang_chay = False
        self.luot_sau = None           # datetime lượt quét kế tiếp
        self.luot_cuoi = None          # (datetime xong, số bài cần xe)
        self.dang_dang_nhap = False

        tabs = ttk.Notebook(self)
        tabs.pack(fill="both", expand=True, padx=8, pady=8)
        self._tab_quet(tabs)
        self._tab_nhom(tabs)
        self._tab_telegram(tabs)
        self._nap_cau_hinh()
        self.after(200, self._xa_log)
        # Luồng riêng lo việc gửi file định kỳ, chạy cả khi đang chờ giữa 2 lượt quét
        threading.Thread(target=self._vong_gui_file, daemon=True).start()
        self.after(1000, self._cap_nhat_cho_gui)
        self.protocol("WM_DELETE_WINDOW", self._dong)
        # Bot nhận lệnh Telegram
        self.bot = bot_lenh.BotLenh(lambda: dict(self.cfg), self, self.log)
        threading.Thread(target=self.bot.chay_mai, daemon=True).start()
        self._dong_bo_tu_khoi_dong()
        if self.cfg.get("tu_quet_khi_mo"):
            self.after(5000, self._tu_quet_khi_mo)

    def _dat_logo(self):
        """Logo cửa sổ (và icon trên Dock khi chạy trên macOS)."""
        duong_dan = os.path.join(paths.BUNDLE_DIR, "logo_app.png")
        try:
            self._logo = tk.PhotoImage(file=duong_dan)
            self.iconphoto(True, self._logo)
        except Exception:
            pass   # thiếu file logo thì dùng icon mặc định, không ảnh hưởng chức năng

    # ---------------- Tab Quét ----------------
    def _tab_quet(self, tabs):
        f = ttk.Frame(tabs, padding=10)
        tabs.add(f, text="Quét")

        tk_frame = ttk.LabelFrame(f, text="Tài khoản Facebook", padding=8)
        tk_frame.pack(fill="x")
        self.cb_tai_khoan = ttk.Combobox(tk_frame, state="readonly", width=28)
        self.cb_tai_khoan.pack(side="left")
        ttk.Button(tk_frame, text="Thêm tài khoản", command=self._them_tai_khoan).pack(side="left", padx=4)
        self.nut_dang_nhap = ttk.Button(tk_frame, text="Đăng nhập / mở Chrome", command=self._dang_nhap)
        self.nut_dang_nhap.pack(side="left", padx=4)
        self.nut_xong = ttk.Button(tk_frame, text="✔ Đã đăng nhập xong", command=self.xong_dang_nhap.set)
        # Chỉ hiện trong lúc đang đăng nhập (xem _dang_nhap)
        self.nhan_dang_nhap = tk.Label(
            f, text="👉 Đăng nhập Facebook trong cửa sổ Chrome vừa mở. Tool sẽ tự nhận ra và đóng Chrome khi xong.\n"
                    "    Nếu không tự đóng: đóng Chrome, hoặc bấm nút '✔ Đã đăng nhập xong' ở trên.",
            bg="#FFF4CE", fg="#5C4400", justify="left", anchor="w", padx=8, pady=6)

        nut = ttk.Frame(f, padding=(0, 10))
        nut.pack(fill="x")
        self.nut_mot_lan = ttk.Button(nut, text="▶ Quét 1 lần", command=lambda: self._bat_dau(False))
        self.nut_mot_lan.pack(side="left")
        self.nut_tu_dong = ttk.Button(nut, text="⟳ Quét tự động", command=lambda: self._bat_dau(True))
        self.nut_tu_dong.pack(side="left", padx=6)
        self.nut_dung = ttk.Button(nut, text="■ Dừng", command=self._bam_dung, state="disabled")
        self.nut_dung.pack(side="left")
        ttk.Button(nut, text="Mở file Excel", command=self._mo_excel).pack(side="right")
        tu_chay = ttk.Frame(f)
        tu_chay.pack(fill="x", pady=(0, 6))
        self.v_tu_mo = tk.BooleanVar(value=bool(self.cfg.get("tu_khoi_dong")))
        self.v_tu_quet = tk.BooleanVar(value=bool(self.cfg.get("tu_quet_khi_mo")))
        ttk.Checkbutton(tu_chay, text="Tự mở tool khi bật máy", variable=self.v_tu_mo,
                        command=self._doi_tu_khoi_dong).pack(side="left")
        ttk.Checkbutton(tu_chay, text="Tự bắt đầu quét tự động khi mở tool", variable=self.v_tu_quet,
                        command=lambda: self._luu(im_lang=True)).pack(side="left", padx=(16, 0))
        self.trang_thai = ttk.Label(f, text="Sẵn sàng.")
        self.trang_thai.pack(fill="x")

        self.o_log = ScrolledText(f, height=20, state="disabled", wrap="word", font=("Menlo" if sys.platform == "darwin" else "Consolas", 11))
        self.o_log.pack(fill="both", expand=True, pady=(6, 0))

    # ---------------- Tab Nhóm & từ khoá ----------------
    def _tab_nhom(self, tabs):
        f = ttk.Frame(tabs, padding=10)
        tabs.add(f, text="Nhóm & từ khoá")
        f.columnconfigure((0, 1, 2), weight=1)
        f.rowconfigure(1, weight=1)

        # Mỗi nick có danh sách nhóm riêng; các nick có nhóm sẽ quét đồng thời
        chon_nick = ttk.Frame(f)
        chon_nick.grid(row=0, column=0, sticky="ew")
        ttk.Label(chon_nick, text="Nhóm của nick:").pack(side="left")
        self.cb_nick_nhom = ttk.Combobox(chon_nick, state="readonly", width=14)
        self.cb_nick_nhom.pack(side="left", padx=4)
        self.cb_nick_nhom.bind("<<ComboboxSelected>>", lambda _e: self._doi_nick_nhom())
        self.nhom_nick = {}        # {nick: [link]}
        self.nick_dang_sua = ""    # nick đang hiện trong ô link nhóm
        ttk.Label(f, text="Từ khoá cần xe (mỗi dòng 1 cụm)").grid(row=0, column=1, sticky="w")
        ttk.Label(f, text="Từ khoá loại trừ (bài nhà xe)").grid(row=0, column=2, sticky="w")
        self.o_nhom = tk.Text(f, wrap="none", height=14)
        self.o_can = tk.Text(f, wrap="none", height=14)
        self.o_loai = tk.Text(f, wrap="none", height=14)
        for i, o in enumerate((self.o_nhom, self.o_can, self.o_loai)):
            o.grid(row=1, column=i, sticky="nsew", padx=3, pady=3)

        self.nhan_phan_nhom = ttk.Label(f, text="", foreground="#555")
        self.nhan_phan_nhom.grid(row=3, column=0, columnspan=2, sticky="w")
        tuy_chon = ttk.Frame(f, padding=(0, 8))
        tuy_chon.grid(row=2, column=0, columnspan=3, sticky="ew")
        self.v_cuon = tk.IntVar()
        self.v_chu_ky = tk.IntVar()
        self.v_nghi = tk.IntVar()
        self.v_an = tk.BooleanVar()
        self.v_excel = tk.StringVar()
        ttk.Label(tuy_chon, text="Cuộn tối đa mỗi nhóm:").grid(row=0, column=0, sticky="w")
        ttk.Spinbox(tuy_chon, from_=3, to=100, textvariable=self.v_cuon, width=6).grid(row=0, column=1, sticky="w")
        ttk.Label(tuy_chon, text="Quét tự động mỗi (phút):").grid(row=0, column=2, sticky="w", padx=(16, 0))
        ttk.Spinbox(tuy_chon, from_=5, to=720, textvariable=self.v_chu_ky, width=6).grid(row=0, column=3, sticky="w")
        ttk.Label(tuy_chon, text="Nghỉ giữa 2 nhóm (giây):").grid(row=0, column=4, sticky="w", padx=(16, 0))
        ttk.Spinbox(tuy_chon, from_=3, to=120, textvariable=self.v_nghi, width=6).grid(row=0, column=5, sticky="w")
        ttk.Checkbutton(tuy_chon, text="Ẩn trình duyệt khi quét (dễ bị phát hiện hơn, không khuyến khích)",
                        variable=self.v_an).grid(row=1, column=0, columnspan=4, sticky="w", pady=6)
        self.v_lui = tk.IntVar()
        self.v_xem_lai = tk.BooleanVar()
        bu = ttk.Frame(tuy_chon)
        bu.grid(row=4, column=0, columnspan=6, sticky="w", pady=(0, 6))
        ttk.Label(bu, text="Đọc bù bài bị lỡ (khi tắt tool / nghỉ đêm) tối đa").pack(side="left")
        ttk.Spinbox(bu, from_=1, to=72, textvariable=self.v_lui, width=4).pack(side="left", padx=3)
        ttk.Label(bu, text="giờ").pack(side="left")
        ttk.Checkbutton(bu, text="Lưu bài không có từ khoá nhưng có SĐT + tuyến vào sheet 'Cần xem lại'",
                        variable=self.v_xem_lai).pack(side="left", padx=(16, 0))
        self.v_nghi_dem = tk.BooleanVar()
        self.v_nghi_tu = tk.IntVar()
        self.v_nghi_den = tk.IntVar()
        dem = ttk.Frame(tuy_chon)
        dem.grid(row=3, column=0, columnspan=6, sticky="w", pady=6)
        ttk.Checkbutton(dem, text="Nghỉ ban đêm, không quét từ", variable=self.v_nghi_dem).pack(side="left")
        ttk.Spinbox(dem, from_=0, to=23, textvariable=self.v_nghi_tu, width=4).pack(side="left", padx=3)
        ttk.Label(dem, text="giờ đến").pack(side="left")
        ttk.Spinbox(dem, from_=0, to=23, textvariable=self.v_nghi_den, width=4).pack(side="left", padx=3)
        ttk.Label(dem, text="giờ sáng").pack(side="left")
        ttk.Label(tuy_chon, text="File Excel:").grid(row=2, column=0, sticky="w")
        ttk.Entry(tuy_chon, textvariable=self.v_excel, width=60).grid(row=2, column=1, columnspan=4, sticky="ew")
        ttk.Button(tuy_chon, text="Chọn...", command=self._chon_excel).grid(row=2, column=5, sticky="w", padx=4)

        ttk.Button(f, text="Lưu cài đặt", command=self._luu).grid(row=3, column=2, sticky="e")

    # ---------------- Tab Telegram ----------------
    def _tab_telegram(self, tabs):
        f = ttk.Frame(tabs, padding=10)
        tabs.add(f, text="Telegram")
        self.v_tg_bat = tk.BooleanVar()
        self.v_tg_token = tk.StringVar()
        self.v_tg_chat = tk.StringVar()
        ttk.Checkbutton(f, text="Gửi thông báo Telegram khi có bài cần xe mới", variable=self.v_tg_bat).grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(f, text="Bot token:").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Entry(f, textvariable=self.v_tg_token, width=60, show="•").grid(row=1, column=1, sticky="w")
        ttk.Label(f, text="Chat ID:").grid(row=2, column=0, sticky="w", pady=4)
        ttk.Entry(f, textvariable=self.v_tg_chat, width=30).grid(row=2, column=1, sticky="w")
        ttk.Button(f, text="Tự lấy Chat ID", command=self._lay_chat_id).grid(row=2, column=2, padx=4)

        self.v_tg_nguoi = tk.StringVar()
        quyen = ttk.Frame(f)
        quyen.grid(row=7, column=0, columnspan=3, sticky="w")
        ttk.Label(quyen, text="Chỉ những ID này được dùng lệnh (cách nhau dấu phẩy, trống = mọi người; gõ /id để xem ID):").pack(anchor="w")
        ttk.Entry(quyen, textvariable=self.v_tg_nguoi, width=60).pack(anchor="w", pady=2)
        self.v_tg_tung_bai = tk.BooleanVar()
        self.v_tg_file = tk.BooleanVar()
        self.v_tg_chu_ky = tk.IntVar()
        ttk.Checkbutton(f, text="Gửi tin nhắn ngay khi thấy từng bài", variable=self.v_tg_tung_bai).grid(row=3, column=0, columnspan=3, sticky="w", pady=(10, 0))
        dong_file = ttk.Frame(f)
        dong_file.grid(row=4, column=0, columnspan=3, sticky="w", pady=4)
        ttk.Checkbutton(dong_file, text="Gửi file Excel các bài mới, mỗi", variable=self.v_tg_file).pack(side="left")
        ttk.Spinbox(dong_file, from_=5, to=720, textvariable=self.v_tg_chu_ky, width=5).pack(side="left", padx=4)
        ttk.Label(dong_file, text="phút (không có bài mới thì không gửi)").pack(side="left")

        nut = ttk.Frame(f)
        nut.grid(row=5, column=0, columnspan=3, sticky="ew", pady=8)
        ttk.Button(nut, text="Gửi tin thử", command=self._gui_thu).pack(side="left")
        ttk.Button(nut, text="Gửi file bài mới ngay", command=self._gui_file_ngay).pack(side="left", padx=6)
        self.nhan_cho_gui = ttk.Label(nut, text="")
        self.nhan_cho_gui.pack(side="left", padx=6)
        ttk.Button(nut, text="Lưu cài đặt", command=self._luu).pack(side="right")
        huong_dan = (
            "Cách tạo bot Telegram:\n"
            "1. Mở Telegram, tìm @BotFather, gửi lệnh /newbot, đặt tên → BotFather trả về Bot token.\n"
            "2. Dán token vào ô trên.\n"
            "3. Mở bot vừa tạo, bấm Start (hoặc nhắn 1 tin bất kỳ).\n"
            "4. Bấm 'Tự lấy Chat ID' → bấm 'Gửi tin thử' để kiểm tra.\n"
            "Muốn gửi vào nhóm Telegram: thêm bot vào nhóm, gõ trong nhóm /start@tên_bot (phải có dấu /,\n"
            "tin thường bot không nhận được) rồi bấm 'Tự lấy Chat ID'. Chat ID của nhóm là số âm."
        )
        ttk.Label(f, text=huong_dan, justify="left", foreground="#555").grid(row=6, column=0, columnspan=3, sticky="w", pady=12)

    # ---------------- Cấu hình ----------------
    def _nap_cau_hinh(self):
        c = self.cfg
        self.nhom_nick = {n: list(ds) for n, ds in (c.get("nhom_theo_nick") or {}).items()}
        if not any(self.nhom_nick.values()) and c["nhom"]:
            # Cấu hình bản cũ (1 nick): giao hết nhóm cho nick đang dùng
            nick = c.get("tai_khoan") or next(iter(quet_fb.danh_sach_tai_khoan()), "")
            self.nhom_nick = {nick: list(c["nhom"])} if nick else {}
        self._nap_tai_khoan(c.get("tai_khoan"))
        for o, ds in ((self.o_can, c["tu_khoa_can"]), (self.o_loai, c["tu_khoa_loai"])):
            o.delete("1.0", "end")
            o.insert("1.0", "\n".join(ds))
        self.v_cuon.set(c["cuon_toi_da"])
        self.v_lui.set(c["lui_toi_da_gio"])
        self.v_xem_lai.set(c["luu_bai_xem_lai"])
        self.v_chu_ky.set(c["chu_ky_phut"])
        self.v_nghi.set(c["nghi_giua_nhom_giay"])
        self.v_an.set(c["an_trinh_duyet"])
        self.v_nghi_dem.set(c["nghi_dem_bat"])
        self.v_nghi_tu.set(c["nghi_dem_tu"])
        self.v_nghi_den.set(c["nghi_dem_den"])
        self.v_excel.set(c["file_excel"])
        self.v_tg_bat.set(c["telegram_bat"])
        self.v_tg_token.set(c["telegram_token"])
        self.v_tg_chat.set(c["telegram_chat_id"])
        self.v_tg_nguoi.set(c["telegram_nguoi_ra_lenh"])
        self.v_tg_tung_bai.set(c["telegram_tin_tung_bai"])
        self.v_tg_file.set(c["telegram_gui_file"])
        self.v_tg_chu_ky.set(c["telegram_chu_ky_file_phut"])

    def _nap_tai_khoan(self, chon=None):
        ds = quet_fb.danh_sach_tai_khoan()
        self.cb_tai_khoan["values"] = ds
        if chon in ds:
            self.cb_tai_khoan.set(chon)
        elif ds:
            self.cb_tai_khoan.set(ds[0])
        self.cb_nick_nhom["values"] = ds + [n for n, v in self.nhom_nick.items() if v and n not in ds]
        self.cb_nick_nhom.set(self.cb_tai_khoan.get())
        self._doi_nick_nhom()

    def _cat_o_nhom(self):
        """Cất nội dung ô link nhóm vào nick đang sửa, cập nhật dòng tóm tắt."""
        if self.nick_dang_sua:
            self.nhom_nick[self.nick_dang_sua] = self._dong_cua(self.o_nhom)
        self.nhan_phan_nhom.config(text="Đang giao: " + (bot_lenh.mo_ta_nick(
            {"nhom_theo_nick": self.nhom_nick}) if any(self.nhom_nick.values()) else "chưa có nhóm nào"))

    def _doi_nick_nhom(self):
        self._cat_o_nhom()
        self.nick_dang_sua = self.cb_nick_nhom.get()
        self.o_nhom.delete("1.0", "end")
        self.o_nhom.insert("1.0", "\n".join(self.nhom_nick.get(self.nick_dang_sua, [])))

    @staticmethod
    def _dong_cua(o):
        return [d.strip() for d in o.get("1.0", "end").splitlines() if d.strip()]

    def _thu_thap(self):
        try:
            so = (int(self.v_cuon.get()), int(self.v_chu_ky.get()), int(self.v_nghi.get()),
                  int(self.v_tg_chu_ky.get()), int(self.v_nghi_tu.get()), int(self.v_nghi_den.get()),
                  int(self.v_lui.get()))
        except (tk.TclError, ValueError):
            raise ValueError("Các ô cuộn / chu kỳ / thời gian nghỉ / chu kỳ gửi file / giờ đọc bù phải là số.")
        self._cat_o_nhom()
        theo_nick = {n: list(ds) for n, ds in self.nhom_nick.items() if ds}
        self.cfg.update({
            "tai_khoan": self.cb_tai_khoan.get(),
            "nhom": list(dict.fromkeys(l for ds in theo_nick.values() for l in ds)),
            "nhom_theo_nick": theo_nick,
            "tu_khoa_can": self._dong_cua(self.o_can),
            "tu_khoa_loai": self._dong_cua(self.o_loai),
            "cuon_toi_da": max(3, so[0]),
            "lui_toi_da_gio": min(72, max(1, so[6])),
            "luu_bai_xem_lai": bool(self.v_xem_lai.get()),
            "chu_ky_phut": max(5, so[1]),
            "nghi_giua_nhom_giay": max(3, so[2]),
            "an_trinh_duyet": bool(self.v_an.get()),
            "nghi_dem_bat": bool(self.v_nghi_dem.get()),
            "nghi_dem_tu": min(23, max(0, so[4])),
            "nghi_dem_den": min(23, max(0, so[5])),
            "file_excel": self.v_excel.get().strip() or cau_hinh.MAC_DINH["file_excel"],
            "telegram_bat": bool(self.v_tg_bat.get()),
            "telegram_token": thong_bao.lam_sach(self.v_tg_token.get()),
            "telegram_chat_id": thong_bao.lam_sach(self.v_tg_chat.get()),
            "telegram_nguoi_ra_lenh": self.v_tg_nguoi.get().strip(),
            "telegram_tin_tung_bai": bool(self.v_tg_tung_bai.get()),
            "tu_khoi_dong": bool(self.v_tu_mo.get()),
            "tu_quet_khi_mo": bool(self.v_tu_quet.get()),
            "telegram_gui_file": bool(self.v_tg_file.get()),
            "telegram_chu_ky_file_phut": max(5, so[3]),
        })
        return self.cfg

    def _luu(self, im_lang=False):
        try:
            cau_hinh.ghi(self._thu_thap())
        except Exception as e:
            messagebox.showerror("Lỗi", str(e))
            return False
        if not im_lang:
            self.log("Đã lưu cài đặt.")
        return True

    # ---------------- Hành động ----------------
    def _them_tai_khoan(self):
        ten = simpledialog.askstring("Thêm tài khoản", "Đặt tên cho tài khoản (vd: nick_chinh):", parent=self)
        if not ten:
            return
        thu_muc = quet_fb.thu_muc_profile(ten)
        os.makedirs(thu_muc, exist_ok=True)
        self._nap_tai_khoan(os.path.basename(thu_muc))
        self._dang_nhap()

    def _dang_nhap(self):
        ten = self.cb_tai_khoan.get()
        if not ten:
            messagebox.showinfo("Chưa có tài khoản", "Bấm 'Thêm tài khoản' trước.")
            return
        if self._dang_chay():
            messagebox.showinfo("Đang bận", "Hãy dừng quét trước khi đăng nhập.")
            return
        self.xong_dang_nhap.clear()
        self.dang_dang_nhap = True
        self.nut_xong.pack(side="left", padx=4)
        self.nhan_dang_nhap.pack(fill="x", pady=(6, 0), after=self.nut_xong.master)
        self.nut_dang_nhap.config(state="disabled")
        self._khoa_nut(True)

        def chay():
            try:
                quet_fb.dang_nhap(ten, self.xong_dang_nhap, self.log)
            except Exception as e:
                self.log(f"❌ {e}")
            finally:
                self._goi_ui(self._dang_nhap_xong)

        self.luong = threading.Thread(target=chay, daemon=True)
        self.luong.start()

    def _dang_nhap_xong(self):
        self.dang_dang_nhap = False
        self.nut_xong.pack_forget()
        self.nhan_dang_nhap.pack_forget()
        self.nut_dang_nhap.config(state="normal")
        self.lift()   # đưa tool lên trước sau khi Chrome đóng
        self._khoa_nut(False)

    def _bat_dau(self, tu_dong):
        if self._dang_chay() or not self._luu(im_lang=True):
            return
        cfg = dict(self.cfg)
        if not cfg["tai_khoan"]:
            messagebox.showinfo("Chưa có tài khoản", "Bấm 'Thêm tài khoản' và đăng nhập Facebook trước.")
            return
        if not cfg["nhom"]:
            messagebox.showinfo("Chưa có nhóm", "Nhập link nhóm ở tab 'Nhóm & từ khoá'.")
            return
        self.dung.clear()
        self.quet_ngay.clear()
        self.tu_dong_dang_chay = tu_dong
        self._khoa_nut(True)
        self.nut_dung.config(state="normal")

        def chay():
            # Quét tự động: giữ máy không ngủ suốt thời gian chạy (kể cả lúc chờ / nghỉ đêm)
            giu = giu_may_thuc.GiuMayThuc(self.log) if tu_dong else None
            try:
                if giu:
                    giu.__enter__()
                loi_lien_tiep = 0
                nick_hong = {}   # nick bị checkpoint / hết phiên: bỏ qua tới khi bật quét lại
                while True:
                    if tu_dong and chong_ban.dang_gio_nghi(cfg) and not self.quet_ngay.is_set():
                        het_nghi = chong_ban.luc_het_gio_nghi(cfg)
                        self.log(f"🌙 Đang giờ nghỉ đêm, sẽ quét lại lúc {het_nghi:%H:%M %d/%m}.")
                        self.che_do, self.luot_sau = "nghi_dem", het_nghi
                        self._cho(het_nghi.timestamp(), "Nghỉ đêm, quét lại sau")
                        continue
                    # /quet (quét ngay) và bấm quét 1 lượt: vào tất cả nhóm. Tự động: nhóm ít bài vào thưa hơn.
                    chon_loc = tu_dong and not self.quet_ngay.is_set()
                    self.quet_ngay.clear()
                    self.che_do, self.luot_sau = "dang_quet", None
                    self._dat_trang_thai("Đang quét...")
                    self.log(f"===== Bắt đầu lượt quét {datetime.now():%H:%M %d/%m} =====")
                    bat_dau_luot = time.time()
                    try:
                        kq = quet_fb.quet_mot_luot(cfg, self.dung, self.log, chon_loc=chon_loc,
                                                   nick_hong=nick_hong, bao_hong=self._bao_nick_hong,
                                                   bao_treo=self._bao_nick_treo)
                        loi_lien_tiep = 0
                        self.luot_cuoi = (datetime.now(), len(kq))
                        self.log(f"===== Xong lượt: {len(kq)} bài cần xe mới =====")
                    except (quet_fb.DungLai, quet_fb.LoiFacebook):
                        raise
                    except Exception as e:
                        # Chạy 24/7: lỗi lặt vặt (Chrome treo, mất mạng...) không được làm dừng hẳn
                        if not tu_dong:
                            raise
                        loi_lien_tiep += 1
                        self.log(f"❌ Lỗi lượt quét: {e} — thử lại sau 5 phút.")
                        if loi_lien_tiep == 3:
                            self._bao_tele(f"⚠ Tool quét lỗi 3 lượt liền: {e}\nVẫn đang tự thử lại mỗi 5 phút.")
                        self.che_do, self.luot_sau = "cho", datetime.now() + timedelta(minutes=5)
                        self._cho(time.time() + 300, "Thử lại sau lỗi")
                        continue
                    if not tu_dong:
                        break
                    cho, nghi_dai = chong_ban.thoi_gian_cho_luot_sau(cfg["chu_ky_phut"], time.time() - bat_dau_luot)
                    luc = datetime.fromtimestamp(time.time() + cho)
                    self.log(f"Lượt sau lúc {luc:%H:%M}" + (" (nghỉ dài hơn thường lệ)" if nghi_dai else "") + ".")
                    self.che_do, self.luot_sau = "cho", luc
                    self._cho(time.time() + cho, "Chờ lượt tiếp theo")
            except quet_fb.DungLai:
                self.log("Đã dừng.")
            except quet_fb.LoiFacebook as e:
                self.log(f"❌ {e}")
                loi = str(e)
                self._bao_tele(f"🛑 <b>Tool đã DỪNG quét</b>\n{html.escape(loi)}\n\nXử lý xong thì gõ /batdau để chạy lại.")
                self._goi_ui(lambda: messagebox.showwarning("Cần xử lý", loi))
            except Exception as e:
                self.log(f"❌ Lỗi: {e}")
            finally:
                if giu:
                    giu.__exit__(None, None, None)
                self.che_do, self.luot_sau, self.tu_dong_dang_chay = "nghi", None, False
                self._dat_trang_thai("Sẵn sàng.")
                self._goi_ui(self._ket_thuc)

        self.luong = threading.Thread(target=chay, daemon=True)
        self.luong.start()

    def _cho(self, het, nhan):
        """Đếm ngược tới mốc `het` (timestamp), bấm Dừng là thoát ngay."""
        while time.time() < het:
            if self.dung.is_set():
                raise quet_fb.DungLai()
            if self.quet_ngay.is_set():
                self.log("📩 Quét ngay theo lệnh Telegram.")
                return
            con = int(het - time.time())
            self._dat_trang_thai(f"{nhan}: {con // 3600:02d}:{con % 3600 // 60:02d}:{con % 60:02d}")
            time.sleep(1)

    # ---------------- Telegram: báo tin + trả lời lệnh ----------------
    def _bao_tele(self, noi_dung):
        c = self.cfg
        if c.get("telegram_bat") and c.get("telegram_token") and c.get("telegram_chat_id"):
            thong_bao.gui_telegram(c["telegram_token"], c["telegram_chat_id"], noi_dung)

    def _bao_nick_hong(self, nick, loi):
        self._bao_tele(f"⚠ <b>Nick {html.escape(nick)} tạm ngừng quét</b>\n{html.escape(loi)}\n\n"
                       "Các nick khác vẫn chạy, nhưng nhóm của nick này CHƯA được quét. "
                       "Xử lý: bấm Dừng, đăng nhập lại nick này trên máy rồi bật quét lại.")

    def _bao_nick_treo(self, nick):
        self._bao_tele(f"⚠ Chrome của nick <b>{html.escape(nick)}</b> bị treo, tool bỏ qua nick này và chạy tiếp. "
                       "Nếu còn lặp lại: đóng cửa sổ Chrome của nick đó hoặc mở lại tool.")

    def trang_thai_bot(self):
        """Trả lời /trangthai (gọi từ luồng bot, chỉ đọc dữ liệu)."""
        cd = {"nghi": "⏸ Đang KHÔNG quét", "dang_quet": "🔎 Đang quét",
              "cho": "⏳ Đang chờ lượt sau", "nghi_dem": "🌙 Đang nghỉ đêm"}[self.che_do]
        dong = [f"<b>{cd}</b>" + (" (chế độ tự động)" if self.tu_dong_dang_chay else "")]
        if self.luot_sau:
            dong.append(f"Lượt sau: {self.luot_sau:%H:%M %d/%m}")
        if self.luot_cuoi:
            dong.append(f"Lượt gần nhất: {self.luot_cuoi[0]:%H:%M}, được {self.luot_cuoi[1]} khách")
        hom_nay = datetime.now().date()
        tat_ca = luu_tru.doc_tat_ca(self.cfg["file_excel"])
        n = sum(1 for d in tat_ca if (luu_tru._khoa_sap_xep(d) or datetime.min).date() == hom_nay
                and not luu_tru.la_dang_lai(d))
        dong.append(f"Hôm nay: <b>{n}</b> khách cần xe")
        cho = gui_dinh_ky.so_bai_cho()
        if cho:
            dong.append(f"Chờ gửi file: {cho} bài")
        if thong_bao.so_tin_dang_cho():
            dong.append(f"Tin nhắn đang xếp hàng gửi: {thong_bao.so_tin_dang_cho()}")
        dong.append(f"Nick: {html.escape(bot_lenh.mo_ta_nick(self.cfg))}"
                    f" · chu kỳ {self.cfg.get('chu_ky_phut')} phút")
        if not self.tu_dong_dang_chay:
            dong.append("\nGõ /batdau để bật quét tự động.")
        return "\n".join(dong)

    def lenh_quet(self):
        if self.dang_dang_nhap:
            return "Đang mở Chrome để đăng nhập Facebook trên máy — xong rồi hãy gõ lại lệnh."
        if not self._dang_chay():
            self._goi_ui(lambda: self._bat_dau(False))
            return "🔎 Bắt đầu quét 1 lượt. Có khách mới sẽ báo về đây."
        if self.che_do == "dang_quet":
            return "Tool đang quét rồi, đợi chút nhé."
        self.quet_ngay.set()
        return "🔎 Bỏ qua thời gian chờ, quét ngay bây giờ."

    def lenh_bat_dau(self):
        if self.dang_dang_nhap:
            return "Đang mở Chrome để đăng nhập Facebook trên máy — xong rồi hãy gõ lại lệnh."
        if self._dang_chay():
            if self.tu_dong_dang_chay:
                return "Tool đang chạy tự động rồi. Gõ /trangthai để xem chi tiết."
            return "Tool đang quét 1 lượt, xong lượt này hãy gõ lại /batdau."
        self._goi_ui(lambda: self._bat_dau(True))
        return "✅ Đã bật quét tự động."

    def lenh_dung(self):
        if self.dang_dang_nhap or not self._dang_chay():
            return "Tool đang không quét."
        self._goi_ui(self._bam_dung)
        return "■ Đang dừng quét. Gõ /batdau để chạy lại."

    # ---------------- Tự khởi động ----------------
    def _dong_bo_tu_khoi_dong(self):
        """Giữ file khởi động của hệ điều hành khớp với ô tích (và đường dẫn tool hiện tại)."""
        if self.cfg.get("tu_khoi_dong"):
            ok, tb = tu_khoi_dong.bat()
            if not ok:
                self.log(f"⚠ {tb}")
        elif tu_khoi_dong.dang_bat():
            tu_khoi_dong.tat()

    def _doi_tu_khoi_dong(self):
        bat = bool(self.v_tu_mo.get())
        ok, tb = tu_khoi_dong.bat() if bat else tu_khoi_dong.tat()
        self.log(("" if ok else "⚠ ") + tb)
        if not ok:
            self.v_tu_mo.set(not bat)
        self._luu(im_lang=True)

    def _tu_quet_khi_mo(self):
        if self._dang_chay():
            return
        if not (self.cfg.get("tai_khoan") and self.cfg.get("nhom")):
            self.log("Chưa có tài khoản hoặc nhóm nên chưa tự quét được.")
            return
        self.log("🔄 Tự bắt đầu quét tự động khi mở tool.")
        self._bat_dau(True)
        if self._dang_chay():
            self._bao_tele(f"🔄 Tool đã mở lúc {datetime.now():%H:%M %d/%m} và bắt đầu quét tự động.\nGõ /lenh để xem các lệnh.")

    def _bam_dung(self):
        self.dung.set()
        self.log("Đang dừng, chờ thao tác hiện tại xong...")

    def _ket_thuc(self):
        self._khoa_nut(False)
        self.nut_dung.config(state="disabled")

    def _khoa_nut(self, khoa):
        s = "disabled" if khoa else "normal"
        self.nut_mot_lan.config(state=s)
        self.nut_tu_dong.config(state=s)

    def _dang_chay(self):
        return self.luong is not None and self.luong.is_alive()

    def _mo_excel(self):
        f = self.v_excel.get().strip()
        if f and os.path.exists(f):
            mo_file(f)
        else:
            messagebox.showinfo("Chưa có file", "Chưa có kết quả nào được lưu.")

    def _chon_excel(self):
        f = filedialog.asksaveasfilename(defaultextension=".xlsx", filetypes=[("Excel", "*.xlsx")],
                                         initialfile=os.path.basename(self.v_excel.get() or "ket_qua_can_xe.xlsx"))
        if f:
            self.v_excel.set(f)

    def _lay_chat_id(self):
        token = thong_bao.lam_sach(self.v_tg_token.get())
        self.v_tg_token.set(token)   # hiện lại token đã làm sạch
        if not token:
            messagebox.showinfo("Thiếu token", "Nhập Bot token trước.")
            return
        # Bot của tool đang chạy thì nó đã đọc mất tin nhắn mới -> lấy từ những chat bot đã ghi nhớ
        chat_id, loi = None, ""
        if self.bot.chat_la:
            moi_nhat = max(self.bot.chat_la.items(), key=lambda x: x[1][2])
            chat_id, ten = moi_nhat[0], moi_nhat[1][0]
            if not messagebox.askyesno("Lấy Chat ID", f"Dùng chat '{ten}' (Chat ID {chat_id})?\n\n"
                                       "Tin nhắn, file và lệnh sẽ chuyển sang chat này."):
                return
            self.bot.chat_la.pop(chat_id, None)
        if not chat_id:
            chat_id, loi = thong_bao.lay_chat_id(token)
        if chat_id:
            self.v_tg_chat.set(chat_id)
            self._luu(im_lang=True)
            messagebox.showinfo("OK", f"Chat ID: {chat_id}")
        else:
            messagebox.showwarning("Chưa lấy được", loi)

    def _gui_thu(self):
        ok, loi = thong_bao.gui_telegram(self.v_tg_token.get(), self.v_tg_chat.get(),
                                         "✅ Tool quét nhóm cần xe đã kết nối Telegram thành công.")
        if ok:
            messagebox.showinfo("OK", "Đã gửi tin thử, kiểm tra Telegram.")
        else:
            messagebox.showwarning("Lỗi", loi)

    def _vong_gui_file(self):
        while True:
            try:
                gui_dinh_ky.gui_neu_den_gio(dict(self.cfg), self.log)
            except Exception as e:
                self.log(f"⚠ Lỗi gửi file định kỳ: {e}")
            time.sleep(30)

    def _gui_file_ngay(self):
        if not self._luu(im_lang=True):
            return
        cfg = dict(self.cfg)
        if not (cfg["telegram_bat"] and cfg["telegram_gui_file"]):
            messagebox.showinfo("Chưa bật", "Hãy tích 'Gửi thông báo Telegram' và 'Gửi file Excel các bài mới'.")
            return
        threading.Thread(target=lambda: gui_dinh_ky.gui_neu_den_gio(cfg, self.log, ep=True), daemon=True).start()

    def _cap_nhat_cho_gui(self):
        try:
            n = gui_dinh_ky.so_bai_cho()
            self.nhan_cho_gui.config(text=f"Đang chờ gửi: {n} bài" if n else "")
        except Exception:
            pass
        self.after(5000, self._cap_nhat_cho_gui)

    # ---------------- Log ----------------
    def log(self, msg):
        dong = f"[{datetime.now():%H:%M:%S}] {msg}"
        self.hang_log.put(dong)
        ghi_nhat_ky(dong)

    def _dat_trang_thai(self, s):
        self._goi_ui(lambda: self.trang_thai.config(text=s))
        hien_trang_thai_terminal(s)

    def _goi_ui(self, ham):
        """Luồng phụ không được đụng trực tiếp vào tkinter: gửi việc sang luồng chính."""
        self.hang_ui.put(ham)

    def _xa_log(self):
        while not self.hang_ui.empty():
            try:
                self.hang_ui.get_nowait()()
            except Exception as e:
                self.hang_log.put(f"[{datetime.now():%H:%M:%S}] ⚠ Lỗi giao diện: {e}")
        dong = []
        while not self.hang_log.empty():
            dong.append(self.hang_log.get_nowait())
        if dong:
            self.o_log.config(state="normal")
            self.o_log.insert("end", "\n".join(dong) + "\n")
            # Giữ log gọn, tránh chậm khi chạy tự động nhiều ngày
            so_dong = int(self.o_log.index("end-1c").split(".")[0])
            if so_dong > 3000:
                self.o_log.delete("1.0", f"{so_dong - 2000}.0")
            self.o_log.see("end")
            self.o_log.config(state="disabled")
        self.after(300, self._xa_log)

    def _dong(self):
        if self._dang_chay() and not messagebox.askyesno("Thoát", "Tool đang chạy. Thoát luôn?"):
            return
        self.dung.set()
        self.xong_dang_nhap.set()
        try:
            cau_hinh.ghi(self._thu_thap())
        except Exception:
            pass
        # Chờ luồng quét đóng Chrome gọn gàng (tối đa 20 giây). Tắt ngang thì Chrome bị
        # bỏ lại, lần mở sau báo "profile đang được dùng" và chế độ tự động bị dừng.
        if self._dang_chay():
            self.trang_thai.config(text="Đang đóng Chrome, chờ chút...")
            het = time.time() + 20
            while self._dang_chay() and time.time() < het:
                self.update()
                time.sleep(0.1)
        ghi_nhat_ky(f"[{datetime.now():%H:%M:%S}] Đã đóng tool.")
        self.destroy()


if __name__ == "__main__":
    if not tu_khoi_dong.giu_khoa_mot_ban():
        # Đã có 1 bản tool đang mở: không mở thêm (2 bản sẽ tranh nhau Chrome, Excel, Telegram)
        if tu_khoi_dong.CO_TU_DONG not in sys.argv:
            goc = tk.Tk()
            goc.withdraw()
            messagebox.showinfo("Tool đang mở", "Tool quét nhóm đang chạy rồi (có thể đang ẩn sau cửa sổ khác).")
            goc.destroy()
        sys.exit(0)
    ghi_nhat_ky(f"[{datetime.now():%H:%M:%S}] ===== Mở tool"
                + (" (tự mở khi bật máy)" if tu_khoi_dong.CO_TU_DONG in sys.argv else "") + " =====")
    UngDung().mainloop()
