"""
Bộ điều khiển của tool: quét, nghỉ đêm, nhận lệnh Telegram, lưu cài đặt, nhật ký.

Không dính tới giao diện nào. Giao diện (gui.py, cửa sổ pywebview) chỉ gọi các hàm
ở đây và hỏi trạng thái mỗi giây để vẽ lại; lệnh Telegram cũng gọi thẳng vào đây.
"""
import html
import os
import subprocess
import sys
import threading
import time
from collections import deque
from datetime import datetime, timedelta

import bot_lenh
import cau_hinh
import chong_ban
import giu_may_thuc
import gui_dinh_ky
import luu_tru
import nhom_phu
import paths
import quet_fb
import thong_bao
import tu_khoi_dong

_khoa_nhat_ky = threading.Lock()
FILE_NHAT_KY = paths.data_path("nhat_ky.log")


def _co_terminal():
    try:
        return sys.stdout is not None and sys.stdout.isatty()
    except Exception:
        return False


_XOA_DONG = ("\r" + " " * 100 + "\r" if sys.platform == "win32" else "\r\033[K") if _co_terminal() else ""
_trang_thai_cuoi = [""]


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


def _so(gia_tri, ten):
    try:
        return int(str(gia_tri).strip())
    except (TypeError, ValueError):
        raise ValueError(f"Ô '{ten}' phải là số.")


class DieuKhien:
    GIU_NHAT_KY = 3000   # số dòng nhật ký giữ trong bộ nhớ cho giao diện

    def __init__(self):
        self.cfg = cau_hinh.doc()
        self.dung = threading.Event()
        self.xong_dang_nhap = threading.Event()
        self.quet_ngay = threading.Event()   # lệnh /quet: bỏ qua thời gian chờ, quét luôn
        self.luong = None
        self._khoa_bat = threading.Lock()
        # Trạng thái để giao diện vẽ và để trả lời lệnh /trangthai
        self.che_do = "nghi"           # nghi | dang_quet | cho | nghi_dem
        self.tu_dong_dang_chay = False
        self.luot_sau = None           # datetime lượt quét kế tiếp
        self.luot_cuoi = None          # (datetime xong, số khách mới, số giây)
        self.dang_dang_nhap = False
        self.nick_dang_nhap = ""
        self.trang_thai_chu = "Sẵn sàng."
        self.nick_hong = {}            # nick bị checkpoint / hết phiên trong lần chạy này
        self.khach_hom_nay = None      # đếm nền, đọc Excel có thể mất vài giây
        self._dem_lai = threading.Event()
        self._cho_gui = (0.0, 0)       # (lúc đếm, số khách chờ gửi file)
        # Nhật ký cho giao diện: (số thứ tự, "HH:MM:SS", nội dung)
        self._khoa_log = threading.Lock()
        self.nhat_ky = deque(maxlen=self.GIU_NHAT_KY)
        self._so_log = 0
        # Thông báo cần hiện lên giao diện (thay cho hộp thoại): (số thứ tự, loại, tiêu đề, nội dung)
        self.thong_bao_ui = deque(maxlen=50)
        self._so_tb = 0
        self.ban_nhap = None           # cài đặt đang sửa trên giao diện, chưa bấm Lưu
        self.khi_dang_nhap_xong = None # giao diện gắn vào để đưa cửa sổ lên trước
        self.bot = None

    # ---------------- Khởi động ----------------
    def khoi_dong(self):
        threading.Thread(target=self._vong_gui_file, daemon=True).start()
        threading.Thread(target=self._vong_dem_khach, daemon=True).start()
        self.bot = bot_lenh.BotLenh(lambda: dict(self.cfg), self, self.log)
        threading.Thread(target=self.bot.chay_mai, daemon=True).start()
        self._dong_bo_tu_khoi_dong()
        if self.cfg.get("tu_quet_khi_mo"):
            threading.Timer(5, self._tu_quet_khi_mo).start()

    # ---------------- Nhật ký & thông báo ----------------
    def log(self, msg):
        gio = f"{datetime.now():%H:%M:%S}"
        dong = f"[{gio}] {msg}"
        with self._khoa_log:
            self._so_log += 1
            self.nhat_ky.append((self._so_log, gio, str(msg)))
        ghi_nhat_ky(dong)

    def log_sau(self, sau_so):
        with self._khoa_log:
            return [{"id": i, "gio": g, "chu": c} for i, g, c in self.nhat_ky if i > sau_so]

    def xoa_log(self):
        with self._khoa_log:
            self.nhat_ky.clear()

    def bao_ui(self, loai, tieu_de, noi_dung=""):
        """Hiện thông báo trên giao diện. loai: thanh_cong | canh_bao | loi | thong_tin."""
        with self._khoa_log:
            self._so_tb += 1
            self.thong_bao_ui.append((self._so_tb, loai, tieu_de, noi_dung))

    def thong_bao_sau(self, sau_so):
        with self._khoa_log:
            return [{"id": i, "loai": l, "tieu_de": t, "noi_dung": n} for i, l, t, n in self.thong_bao_ui if i > sau_so]

    def _dat_trang_thai(self, s):
        self.trang_thai_chu = s
        hien_trang_thai_terminal(s)

    # ---------------- Cài đặt ----------------
    def du_lieu_cai_dat(self):
        """Toàn bộ cài đặt cho giao diện (dạng JSON)."""
        c = self.cfg
        theo_nick = {n: list(ds) for n, ds in (c.get("nhom_theo_nick") or {}).items()}
        if not any(theo_nick.values()) and c.get("nhom"):
            # Cấu hình bản cũ (1 nick): giao hết nhóm cho nick đang dùng
            nick = c.get("tai_khoan") or next(iter(quet_fb.danh_sach_tai_khoan()), "")
            theo_nick = {nick: list(c["nhom"])} if nick else {}
        return {
            "tai_khoan": c.get("tai_khoan") or "",
            "nhom_theo_nick": theo_nick,
            "tu_khoa_can": list(c.get("tu_khoa_can") or []),
            "tu_khoa_loai": list(c.get("tu_khoa_loai") or []),
            "cuon_toi_da": c["cuon_toi_da"], "lui_toi_da_gio": c["lui_toi_da_gio"],
            "luu_bai_xem_lai": bool(c["luu_bai_xem_lai"]), "chu_ky_phut": c["chu_ky_phut"],
            "nghi_giua_nhom_giay": c["nghi_giua_nhom_giay"], "an_trinh_duyet": bool(c["an_trinh_duyet"]),
            "nghi_dem_bat": bool(c["nghi_dem_bat"]), "nghi_dem_tu": c["nghi_dem_tu"], "nghi_dem_den": c["nghi_dem_den"],
            "file_excel": c["file_excel"],
            "telegram_bat": bool(c["telegram_bat"]), "telegram_token": c["telegram_token"],
            "telegram_chat_id": c["telegram_chat_id"], "telegram_nguoi_ra_lenh": c["telegram_nguoi_ra_lenh"],
            "telegram_tin_tung_bai": bool(c["telegram_tin_tung_bai"]), "telegram_gui_file": bool(c["telegram_gui_file"]),
            "telegram_chu_ky_file_phut": c["telegram_chu_ky_file_phut"],
            "telegram_nhom_phu": list(c.get("telegram_nhom_phu") or []),
            "tu_khoi_dong": bool(c.get("tu_khoi_dong")), "tu_quet_khi_mo": bool(c.get("tu_quet_khi_mo")),
            "tat_ca_tinh": nhom_phu.TAT_CA_TINH,
        }

    def _chuan_hoa(self, d):
        """Kiểm tra + chuẩn hoá cài đặt gửi lên từ giao diện. Sai -> ValueError (câu báo lỗi tiếng Việt)."""
        def ds_dong(v):
            if isinstance(v, str):
                v = v.splitlines()
            return [str(x).strip() for x in (v or []) if str(x).strip()]

        theo_nick = {str(n): ds_dong(ds) for n, ds in (d.get("nhom_theo_nick") or {}).items()}
        theo_nick = {n: ds for n, ds in theo_nick.items() if ds}
        nhom_phu_ds = []
        for n in d.get("telegram_nhom_phu") or []:
            tinh, tinh_di, tinh_den = ([t for t in (n.get(k) or []) if t in nhom_phu.TAT_CA_TINH]
                                       for k in ("tinh", "tinh_di", "tinh_den"))
            nhom_phu_ds.append({"ma": str(n.get("ma") or nhom_phu.ma_moi()), "ten": str(n.get("ten") or "").strip(),
                                "chat_id": thong_bao.lam_sach(n.get("chat_id")), "tinh": tinh,
                                "che_do": "tuyen" if n.get("che_do") == "tuyen" else "hoac",
                                "tinh_di": tinh_di, "tinh_den": tinh_den,
                                "nguoi_ra_lenh": str(n.get("nguoi_ra_lenh") or "").strip(),
                                "bat": bool(n.get("bat", True))})
        return {
            "tai_khoan": str(d.get("tai_khoan") or ""),
            "nhom": list(dict.fromkeys(l for ds in theo_nick.values() for l in ds)),
            "nhom_theo_nick": theo_nick,
            "tu_khoa_can": ds_dong(d.get("tu_khoa_can")),
            "tu_khoa_loai": ds_dong(d.get("tu_khoa_loai")),
            "cuon_toi_da": max(3, _so(d.get("cuon_toi_da"), "Cuộn tối đa mỗi nhóm")),
            "lui_toi_da_gio": min(72, max(1, _so(d.get("lui_toi_da_gio"), "Đọc bù tối đa"))),
            "luu_bai_xem_lai": bool(d.get("luu_bai_xem_lai")),
            "chu_ky_phut": max(5, _so(d.get("chu_ky_phut"), "Quét tự động lặp lại mỗi")),
            "nghi_giua_nhom_giay": max(3, _so(d.get("nghi_giua_nhom_giay"), "Nghỉ giữa 2 nhóm")),
            "an_trinh_duyet": bool(d.get("an_trinh_duyet")),
            "nghi_dem_bat": bool(d.get("nghi_dem_bat")),
            "nghi_dem_tu": min(23, max(0, _so(d.get("nghi_dem_tu"), "Nghỉ đêm từ"))),
            "nghi_dem_den": min(23, max(0, _so(d.get("nghi_dem_den"), "Nghỉ đêm đến"))),
            "file_excel": str(d.get("file_excel") or "").strip() or cau_hinh.MAC_DINH["file_excel"],
            "telegram_bat": bool(d.get("telegram_bat")),
            "telegram_token": thong_bao.lam_sach(d.get("telegram_token")),
            "telegram_chat_id": thong_bao.lam_sach(d.get("telegram_chat_id")),
            "telegram_nguoi_ra_lenh": str(d.get("telegram_nguoi_ra_lenh") or "").strip(),
            "telegram_tin_tung_bai": bool(d.get("telegram_tin_tung_bai")),
            "telegram_gui_file": bool(d.get("telegram_gui_file")),
            "telegram_chu_ky_file_phut": max(5, _so(d.get("telegram_chu_ky_file_phut"), "Gửi file mỗi")),
            "telegram_nhom_phu": nhom_phu_ds,
            "tu_khoi_dong": bool(d.get("tu_khoi_dong", self.cfg.get("tu_khoi_dong"))),
            "tu_quet_khi_mo": bool(d.get("tu_quet_khi_mo", self.cfg.get("tu_quet_khi_mo"))),
        }

    def luu(self, d=None, im_lang=False):
        """Lưu cài đặt (d: từ giao diện; None: lưu cái đang có). Trả về (ok, lỗi)."""
        try:
            if d is not None:
                moi = self._chuan_hoa(d)
                self.cfg.update(moi)
            cau_hinh.ghi(self.cfg)
        except Exception as e:
            return False, str(e)
        self.ban_nhap = None
        if not im_lang:
            self.log("Đã lưu cài đặt.")
        return True, ""

    def doi_tu_khoi_dong(self, bat):
        ok, tb = tu_khoi_dong.bat() if bat else tu_khoi_dong.tat()
        self.log(("" if ok else "⚠ ") + tb)
        if ok:
            self.cfg["tu_khoi_dong"] = bool(bat)
            self.luu(im_lang=True)
        return ok, tb

    def doi_tu_quet_khi_mo(self, bat):
        self.cfg["tu_quet_khi_mo"] = bool(bat)
        return self.luu(im_lang=True)

    def _dong_bo_tu_khoi_dong(self):
        """Giữ file khởi động của hệ điều hành khớp với cài đặt (và đường dẫn tool hiện tại)."""
        if self.cfg.get("tu_khoi_dong"):
            ok, tb = tu_khoi_dong.bat()
            if not ok:
                self.log(f"⚠ {tb}")
        elif tu_khoi_dong.dang_bat():
            tu_khoi_dong.tat()

    # ---------------- Nick Facebook ----------------
    @staticmethod
    def _co_phien(nick):
        """Profile Chrome của nick đã có cookie (đã từng đăng nhập)."""
        thu_muc = quet_fb.thu_muc_profile(nick)
        for p in (os.path.join(thu_muc, "Default", "Cookies"), os.path.join(thu_muc, "Default", "Network", "Cookies")):
            if os.path.exists(p) and os.path.getsize(p) > 0:
                return True
        return False

    def danh_sach_nick(self):
        theo_nick = (self.cfg.get("nhom_theo_nick") or {})
        phan = quet_fb.phan_nhom(self.cfg)
        ten = list(dict.fromkeys(quet_fb.danh_sach_tai_khoan() + [n for n, v in theo_nick.items() if v]))
        kq = []
        for n in ten:
            if n in self.nick_hong:
                tt = "can_xu_ly"
            elif self.dang_dang_nhap and n == self.nick_dang_nhap:
                tt = "dang_dang_nhap"
            else:
                tt = "da_dang_nhap" if self._co_phien(n) else "chua_dang_nhap"
            kq.append({"ten": n, "so_nhom": len(phan.get(n, [])), "trang_thai": tt,
                       "loi": self.nick_hong.get(n, "")})
        return kq

    def them_nick(self, ten):
        ten = (ten or "").strip()
        if not ten:
            return False, "Nhập tên nick."
        if self.dang_chay():
            return False, "Hãy dừng quét trước khi thêm nick (cần mở Chrome để đăng nhập)."
        thu_muc = quet_fb.thu_muc_profile(ten)
        os.makedirs(thu_muc, exist_ok=True)
        ten = os.path.basename(thu_muc)
        ok, loi = self.dang_nhap(ten)
        return ok, (loi or ten)

    def dang_nhap(self, ten):
        if not ten:
            return False, "Chọn nick trước."
        if self.dang_chay():
            return False, "Hãy dừng quét trước khi đăng nhập."
        self.xong_dang_nhap.clear()
        self.dang_dang_nhap, self.nick_dang_nhap = True, ten

        def chay():
            try:
                quet_fb.dang_nhap(ten, self.xong_dang_nhap, self.log)
            except Exception as e:
                self.log(f"❌ {e}")
            finally:
                self.dang_dang_nhap = False
                self.nick_hong.pop(ten, None)
                if self.khi_dang_nhap_xong:
                    try:
                        self.khi_dang_nhap_xong()
                    except Exception:
                        pass

        self.luong = threading.Thread(target=chay, daemon=True)
        self.luong.start()
        return True, ""

    # ---------------- Quét ----------------
    def dang_chay(self):
        return self.luong is not None and self.luong.is_alive()

    def bat_dau(self, tu_dong):
        """Bắt đầu quét (1 lượt hoặc tự động). Trả về (ok, lỗi)."""
        with self._khoa_bat:
            if self.dang_chay():
                return False, "Tool đang chạy rồi."
            if self.ban_nhap is not None:
                ok, loi = self.luu(self.ban_nhap, im_lang=True)
                if not ok:
                    return False, loi
            cfg = dict(self.cfg)
            if not cfg["tai_khoan"] and not any((cfg.get("nhom_theo_nick") or {}).values()):
                return False, "Chưa có nick Facebook. Vào trang Nick & nhóm, bấm 'Thêm nick' và đăng nhập."
            if not cfg["nhom"]:
                return False, "Chưa có nhóm nào. Nhập link nhóm ở trang Nick & nhóm."
            self.dung.clear()
            self.quet_ngay.clear()
            self.tu_dong_dang_chay = tu_dong
            self.nick_hong = {}
            self.luong = threading.Thread(target=self._chay, args=(cfg, tu_dong), daemon=True)
            self.luong.start()
            return True, ""

    def _chay(self, cfg, tu_dong):
        # Quét tự động: giữ máy không ngủ suốt thời gian chạy (kể cả lúc chờ / nghỉ đêm)
        giu = giu_may_thuc.GiuMayThuc(self.log) if tu_dong else None
        try:
            if giu:
                giu.__enter__()
            loi_lien_tiep = 0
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
                # Nhóm Telegram phụ sửa trên giao diện lúc đang chạy: áp dụng từ lượt này
                cfg["telegram_nhom_phu"] = self.cfg.get("telegram_nhom_phu") or []
                try:
                    kq = quet_fb.quet_mot_luot(cfg, self.dung, self.log, chon_loc=chon_loc,
                                               nick_hong=self.nick_hong, bao_hong=self._bao_nick_hong,
                                               bao_treo=self._bao_nick_treo)
                    loi_lien_tiep = 0
                    self.luot_cuoi = (datetime.now(), len(kq), int(time.time() - bat_dau_luot))
                    self._dem_lai.set()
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
            self.bao_ui("loi", "Cần xử lý nick Facebook", loi)
        except Exception as e:
            self.log(f"❌ Lỗi: {e}")
            self.bao_ui("loi", "Lượt quét bị lỗi", str(e))
        finally:
            if giu:
                giu.__exit__(None, None, None)
            self.che_do, self.luot_sau, self.tu_dong_dang_chay = "nghi", None, False
            self._dat_trang_thai("Sẵn sàng.")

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

    def bam_dung(self):
        if not self.dang_chay() or self.dang_dang_nhap:
            return False
        self.dung.set()
        self.log("Đang dừng, chờ thao tác hiện tại xong...")
        return True

    def _tu_quet_khi_mo(self):
        if self.dang_chay():
            return
        if not (self.cfg.get("tai_khoan") and self.cfg.get("nhom")):
            self.log("Chưa có tài khoản hoặc nhóm nên chưa tự quét được.")
            return
        self.log("🔄 Tự bắt đầu quét tự động khi mở tool.")
        ok, _ = self.bat_dau(True)
        if ok:
            self._bao_tele(f"🔄 Tool đã mở lúc {datetime.now():%H:%M %d/%m} và bắt đầu quét tự động.\nGõ /lenh để xem các lệnh.")

    # ---------------- Telegram: báo tin + trả lời lệnh ----------------
    def _bao_tele(self, noi_dung):
        c = self.cfg
        if c.get("telegram_bat") and c.get("telegram_token") and c.get("telegram_chat_id"):
            thong_bao.gui_telegram(c["telegram_token"], c["telegram_chat_id"], noi_dung)

    def _bao_nick_hong(self, nick, loi):
        self.bao_ui("canh_bao", f"Nick {nick} tạm ngừng quét", loi)
        self._bao_tele(f"⚠ <b>Nick {html.escape(nick)} tạm ngừng quét</b>\n{html.escape(loi)}\n\n"
                       "Các nick khác vẫn chạy, nhưng nhóm của nick này CHƯA được quét. "
                       "Xử lý: bấm Dừng, đăng nhập lại nick này trên máy rồi bật quét lại.")

    def _bao_nick_treo(self, nick):
        self._bao_tele(f"⚠ Chrome của nick <b>{html.escape(nick)}</b> bị treo, tool bỏ qua nick này và chạy tiếp. "
                       "Nếu còn lặp lại: đóng cửa sổ Chrome của nick đó hoặc mở lại tool.")

    def trang_thai_bot(self, cfg=None):
        """Trả lời /trangthai (gọi từ luồng bot, chỉ đọc dữ liệu). cfg của nhóm phụ: số liệu chỉ của nhóm đó."""
        nhom = nhom_phu.cua(cfg or {})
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
                and not luu_tru.la_dang_lai(d) and (not nhom or nhom_phu.khop_dong(nhom, d)))
        if nhom:
            dong.append(f"Hôm nay: <b>{n}</b> khách {html.escape(nhom_phu.mo_ta_tinh(nhom))}")
            cho = gui_dinh_ky.so_bai_cho(cfg=cfg)
        else:
            dong.append(f"Hôm nay: <b>{n}</b> khách cần xe")
            cho = gui_dinh_ky.so_bai_cho()
        if cho:
            dong.append(f"Chờ gửi file: {cho} bài")
        dang_cho = thong_bao.so_tin_dang_cho(cfg["telegram_chat_id"] if nhom else None)
        if dang_cho:
            dong.append(f"Tin nhắn đang xếp hàng gửi: {dang_cho}")
        dong.append(f"Nick: {html.escape(bot_lenh.mo_ta_nick(self.cfg))}"
                    f" · chu kỳ {self.cfg.get('chu_ky_phut')} phút")
        if not nhom and not self.tu_dong_dang_chay:   # nhóm phụ không bật/tắt quét được
            dong.append("\nGõ /batdau để bật quét tự động.")
        return "\n".join(dong)

    def lenh_quet(self):
        if self.dang_dang_nhap:
            return "Đang mở Chrome để đăng nhập Facebook trên máy — xong rồi hãy gõ lại lệnh."
        if not self.dang_chay():
            ok, loi = self.bat_dau(False)
            return "🔎 Bắt đầu quét 1 lượt. Có khách mới sẽ báo về đây." if ok else f"⚠ {html.escape(loi)}"
        if self.che_do == "dang_quet":
            return "Tool đang quét rồi, đợi chút nhé."
        self.quet_ngay.set()
        return "🔎 Bỏ qua thời gian chờ, quét ngay bây giờ."

    def lenh_bat_dau(self):
        if self.dang_dang_nhap:
            return "Đang mở Chrome để đăng nhập Facebook trên máy — xong rồi hãy gõ lại lệnh."
        if self.dang_chay():
            if self.tu_dong_dang_chay:
                return "Tool đang chạy tự động rồi. Gõ /trangthai để xem chi tiết."
            return "Tool đang quét 1 lượt, xong lượt này hãy gõ lại /batdau."
        ok, loi = self.bat_dau(True)
        return "✅ Đã bật quét tự động." if ok else f"⚠ {html.escape(loi)}"

    def lenh_dung(self):
        if self.dang_dang_nhap or not self.dang_chay():
            return "Tool đang không quét."
        self.bam_dung()
        return "■ Đang dừng quét. Gõ /batdau để chạy lại."

    # ---------------- Telegram: thao tác trên giao diện ----------------
    def tim_chat_moi(self, token):
        """Chat vừa nhắn cho bot (để lấy Chat ID). Trả về (chat_id, tên, lỗi)."""
        token = thong_bao.lam_sach(token)
        if not token:
            return None, "", "Nhập Bot token trước."
        # Bot của tool đang chạy thì nó đã đọc mất tin nhắn mới -> lấy từ những chat bot đã ghi nhớ
        if self.bot and self.bot.chat_la:
            cid, (ten, _loai, _luc) = max(self.bot.chat_la.items(), key=lambda x: x[1][2])
            return cid, ten, ""
        cid, loi = thong_bao.lay_chat_id(token)
        return cid, "", loi

    def da_dung_chat(self, chat_id):
        if self.bot:
            self.bot.chat_la.pop(str(chat_id), None)

    def gui_file_ngay(self):
        cfg = dict(self.cfg)
        if not (cfg["telegram_bat"] and cfg["telegram_gui_file"]):
            return False, "Hãy bật 'Gửi thông báo' và 'Tự gửi file Excel' ở trang Telegram."
        threading.Thread(target=lambda: gui_dinh_ky.gui_neu_den_gio(cfg, self.log, ep=True), daemon=True).start()
        return True, ""

    def _vong_gui_file(self):
        while True:
            try:
                gui_dinh_ky.gui_tat_ca_neu_den_gio(dict(self.cfg), self.log)
            except Exception as e:
                self.log(f"⚠ Lỗi gửi file định kỳ: {e}")
            time.sleep(30)

    # ---------------- Số liệu cho Tổng quan ----------------
    def _vong_dem_khach(self):
        """Đếm khách hôm nay ở luồng nền (đọc Excel có thể mất vài giây). Đếm lại mỗi phút / sau mỗi lượt."""
        while True:
            try:
                hom_nay = datetime.now().date()
                self.khach_hom_nay = sum(
                    1 for d in luu_tru.doc_tat_ca(self.cfg["file_excel"])
                    if (luu_tru._khoa_sap_xep(d) or datetime.min).date() == hom_nay and not luu_tru.la_dang_lai(d))
            except Exception:
                pass
            self._dem_lai.wait(60)
            self._dem_lai.clear()

    def so_cho_gui(self):
        luc, n = self._cho_gui
        if time.time() - luc > 5:
            try:
                n = gui_dinh_ky.so_bai_cho()
            except Exception:
                pass
            self._cho_gui = (time.time(), n)
        return n

    def tom_tat(self, sau_log=0, sau_tb=0):
        """Mọi thứ giao diện cần để vẽ lại (gọi mỗi giây)."""
        con = None
        if self.luot_sau and self.che_do != "dang_quet":
            con = max(0, int((self.luot_sau - datetime.now()).total_seconds()))
        lc = self.luot_cuoi
        return {
            "che_do": "dang_nhap" if self.dang_dang_nhap else self.che_do,
            "tu_dong": self.tu_dong_dang_chay,
            "dang_chay": self.dang_chay() and not self.dang_dang_nhap,
            "dang_dang_nhap": self.dang_dang_nhap,
            "nick_dang_nhap": self.nick_dang_nhap,
            "trang_thai_chu": self.trang_thai_chu,
            "luot_cuoi": {"gio": f"{lc[0]:%H:%M}", "so": lc[1], "giay": lc[2] if len(lc) > 2 else None} if lc else None,
            "luot_sau": f"{self.luot_sau:%H:%M}" if self.luot_sau else None,
            "con_giay": con,
            "chu_ky": self.cfg.get("chu_ky_phut"),
            "khach_hom_nay": self.khach_hom_nay,
            "cho_gui": self.so_cho_gui(),
            "nick": self.danh_sach_nick(),
            "log": self.log_sau(sau_log),
            "thong_bao": self.thong_bao_sau(sau_tb),
        }

    # ---------------- Đóng tool ----------------
    def dong(self):
        """Dừng quét, lưu cài đặt đang sửa, chờ Chrome đóng gọn (tối đa 20 giây)."""
        self.dung.set()
        self.xong_dang_nhap.set()
        if self.ban_nhap is not None:
            self.luu(self.ban_nhap, im_lang=True)
        else:
            try:
                cau_hinh.ghi(self.cfg)
            except Exception:
                pass
        # Tắt ngang thì Chrome bị bỏ lại, lần mở sau báo "profile đang được dùng"
        het = time.time() + 20
        while self.dang_chay() and time.time() < het:
            time.sleep(0.1)
        ghi_nhat_ky(f"[{datetime.now():%H:%M:%S}] Đã đóng tool.")
