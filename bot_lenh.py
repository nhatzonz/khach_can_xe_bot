"""
Nhận lệnh điều khiển tool qua Telegram.

Chạy trong 1 luồng riêng, hỏi Telegram liên tục (long polling) xem có tin nhắn
mới không. CHỈ nghe lệnh từ đúng Chat ID trong cài đặt — người lạ nhắn bot sẽ
bị bỏ qua. Lệnh chỉ có tác dụng khi máy đang bật và tool đang mở.

Các việc đụng tới giao diện (bắt đầu / dừng quét) không làm trực tiếp ở đây mà
gọi qua đối tượng `dieu_khien` (cửa sổ tool) — nó tự chuyển sang luồng giao diện.
"""
import hashlib
import html
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

import gui_dinh_ky
import loc_bai
import luu_tru
import thong_bao
from paths import data_path

THU_MUC_TAM = data_path("file_gui_telegram")

DANH_SACH_LENH = [
    ("lenh", "Xem danh sách lệnh"),
    ("id", "Xem ID Telegram của bạn (để cấp quyền dùng lệnh)"),
    ("trangthai", "Tool đang làm gì, lượt sau lúc nào, hôm nay được bao nhiêu khách"),
    ("cauhinh", "Xem cấu hình hiện tại: nick, nhóm, chu kỳ, kiểu gửi Telegram..."),
    ("quet", "Quét ngay 1 lượt"),
    ("batdau", "Bật quét tự động"),
    ("dung", "Dừng quét"),
    ("file", "Gửi ngay file các bài mới chưa gửi · /file 2h hoặc /file 3h20 để chỉ lấy bài trong khoảng đó · thêm ct để xem chi tiết"),
    ("homnay", "Gửi file toàn bộ khách hôm nay"),
    ("tuyen", "Lọc khách theo tỉnh, vd: /tuyen Thanh Hoá · /tuyen Ha Noi 30 · /tuyen HCM 1h20p · thêm ct để xem chi tiết, all để xem cả khách đã xem"),
]


def _goi_api(token, phuong_thuc, tham_so=None, timeout=35):
    url = f"https://api.telegram.org/bot{thong_bao.lam_sach(token)}/{phuong_thuc}"
    data = urllib.parse.urlencode(tham_so or {}).encode()
    with urllib.request.urlopen(url, data=data, timeout=timeout) as r:
        return json.loads(r.read().decode())


def noi_dung_lenh():
    dong = ["🤖 <b>Các lệnh điều khiển tool</b>", ""]
    for ten, mo_ta in DANH_SACH_LENH:
        dong.append(f"/{ten} — {html.escape(mo_ta)}")
    dong += ["", "Lệnh chỉ chạy khi máy đang bật và tool đang mở."]
    return "\n".join(dong)


def _bat_tat(v):
    return "✅ bật" if v else "❌ tắt"


def duoc_ra_lenh(cfg, id_nguoi):
    """Danh sách trống = ai trong chat cũng dùng được lệnh."""
    ds = re.findall(r"\d+", str(cfg.get("telegram_nguoi_ra_lenh") or ""))
    return not ds or str(id_nguoi) in ds


def mo_ta_nick(cfg):
    """'le_duc (12 nhóm), nick_2 (8 nhóm)' — các nick đang được giao nhóm."""
    import quet_fb
    return ", ".join(f"{n} ({len(ds)} nhóm)" for n, ds in quet_fb.phan_nhom(cfg).items()) or "(chưa chọn)"


def noi_dung_cau_hinh(cfg):
    """Trả lời /cauhinh. Không bao giờ in token (ai có token là điều khiển được bot)."""
    import tu_khoi_dong
    e = html.escape
    nhom = [n for n in cfg.get("nhom", []) if n.strip()]
    dong = ["⚙️ <b>Cấu hình hiện tại</b>", "",
            "<b>Quét</b>",
            f"• Nick Facebook: {e(mo_ta_nick(cfg))}",
            f"• Số nhóm: {len(nhom)}"]
    import quet_fb
    phan = quet_fb.phan_nhom(cfg)
    nick_cua = {l: n for n, ds in phan.items() for l in ds} if len(phan) > 1 else {}
    trang_thai = quet_fb._doc_trang_thai_nhom()
    for n in nhom:
        link = quet_fb.chuan_hoa_link_nhom(n)
        tt = trang_thai.get(link, {})
        ten = tt.get("ten") or ("nhóm " + link.rsplit("/", 1)[-1])
        luc = (f" · quét lúc {datetime.fromtimestamp(tt['lan_thanh_cong']):%H:%M %d/%m}"
               if tt.get("lan_thanh_cong") else " · chưa quét")
        import chong_ban
        td = tt.get("toc_do")
        nhip = (f" · ~{td:g} bài/giờ, {chong_ban.mo_ta_hang(chong_ban.hang_nhom(td))}" if td is not None
                else " · chưa đo tốc độ, quét mọi lượt")
        cua = f" · nick {e(nick_cua[link])}" if link in nick_cua else ""
        dong.append(f"   – {e(ten)}{cua}{luc}{nhip}")
    dong += [
        f"• Chu kỳ quét tự động: {cfg.get('chu_ky_phut')} phút tính từ đầu lượt (lệch ±20%, nghỉ ít nhất 10 phút)",
        "• Nhóm ≥6 bài/giờ quét mọi lượt · 2–6 bài/giờ cách 1 lượt · dưới 2 bài/giờ cách 2 lượt",
        f"• Cuộn tối đa mỗi nhóm: {cfg.get('cuon_toi_da')} lần · đọc bù tối đa {cfg.get('lui_toi_da_gio')} giờ",
        f"• Nghỉ giữa 2 nhóm: từ {cfg.get('nghi_giua_nhom_giay')} giây",
        f"• Nghỉ đêm: " + (f"{cfg.get('nghi_dem_tu')}h → {cfg.get('nghi_dem_den')}h" if cfg.get("nghi_dem_bat") else "❌ tắt"),
        f"• Ẩn trình duyệt: {_bat_tat(cfg.get('an_trinh_duyet'))}",
        f"• Lưu bài 'Cần xem lại': {_bat_tat(cfg.get('luu_bai_xem_lai'))}",
        f"• Từ khoá: {len(cfg.get('tu_khoa_can', []))} cần xe · {len(cfg.get('tu_khoa_loai', []))} loại trừ",
        "",
        "<b>Telegram</b>",
        f"• Gửi thông báo: {_bat_tat(cfg.get('telegram_bat'))}",
        f"• Tin nhắn ngay từng bài: {_bat_tat(cfg.get('telegram_tin_tung_bai'))}",
        "• Người được dùng lệnh: " + (f"{len(re.findall(r'[0-9]+', str(cfg.get('telegram_nguoi_ra_lenh'))))} người"
                                      if cfg.get("telegram_nguoi_ra_lenh") else "mọi người trong nhóm"),
        f"• File Excel bài mới: " + (f"✅ mỗi {cfg.get('telegram_chu_ky_file_phut')} phút" if cfg.get("telegram_gui_file") else "❌ tắt"),
        "",
        "<b>Chạy 24/7</b>",
        f"• Tự mở tool khi bật máy: {_bat_tat(tu_khoi_dong.dang_bat())}",
        f"• Tự quét khi mở tool: {_bat_tat(cfg.get('tu_quet_khi_mo'))}",
        "",
        f"📁 Excel: <code>{e(cfg.get('file_excel', ''))}</code>",
        "",
        "Muốn đổi cấu hình: sửa trong cửa sổ tool trên máy rồi bấm 'Lưu cài đặt'.",
    ]
    return "\n".join(dong)


# Khoảng thời gian gõ ở cuối lệnh /tuyen: "30", "30p", "40 phút", "1h20p", "1h20",
# "1 giờ 20 phút", "1g20", "2h", "2 tiếng", "1 ngày"... Số không kèm đơn vị = phút.
_DV_NGAY = r"ngày|ngay|d"
_DV_GIO = r"giờ|gio|tiếng|tieng|h|g"
_DV_PHUT = r"phút|phut|ph|p|m|min|'"
_RE_KHOANG = re.compile(
    r"(?:^|\s)((?:\d+\s*(?:" + _DV_NGAY + "|" + _DV_GIO + "|" + _DV_PHUT + r")?\s*)+)$", re.I)
_RE_PHAN = re.compile(r"(\d+)\s*(" + _DV_NGAY + "|" + _DV_GIO + "|" + _DV_PHUT + r")?", re.I)


def tach_khoang_thoi_gian(tham_so):
    """'Ha Noi 1h20p' -> ('Ha Noi', 80). Không gõ thời gian -> (tham_so, None)."""
    s = (tham_so or "").strip()
    m = _RE_KHOANG.search(s)
    if not m:
        return s, None
    phut = 0
    for so, dv in _RE_PHAN.findall(m.group(1)):
        dv = dv.lower()
        if re.fullmatch(_DV_NGAY, dv):
            phut += int(so) * 1440
        elif re.fullmatch(_DV_GIO, dv):
            phut += int(so) * 60
        else:
            phut += int(so)
    if phut <= 0:
        return s, None
    return s[:m.start()].strip(), phut


def doc_so_phut(phut):
    """80 -> '1 giờ 20 phút', 2880 -> '48 giờ'."""
    gio, p = divmod(phut, 60)
    if not gio:
        return f"{p} phút"
    return f"{gio} giờ" + (f" {p} phút" if p else "")


KY_TU_MOI_TIN = 3800     # Telegram giới hạn ~4000 ký tự/tin: dài hơn thì tách sang tin tiếp theo
KY_TU_NOI_DUNG = 1500    # nội dung 1 bài dài hơn mức này thì tách thành nhiều phần
_RE_CT = re.compile(r"(?:^|\s)(?:ct|chitiet|chi\s+tiết|chi\s+tiet)(?=\s|$)", re.I)


def tach_co_chi_tiet(tham_so):
    """'Ha Noi 30 ct' -> ('Ha Noi 30', True). Chữ 'ct' gõ ở đâu cũng được."""
    s = tham_so or ""
    moi = _RE_CT.sub(" ", s)
    return re.sub(r"\s+", " ", moi).strip(), moi != s


_RE_ALL = re.compile(r"(?:^|\s)(?:all|tatca|tất\s+cả|tat\s+ca)(?=\s|$)", re.I)


def tach_co_tat_ca(tham_so):
    """'Ha Noi all' -> ('Ha Noi', True): xem cả khách đã xem."""
    s = tham_so or ""
    moi = _RE_ALL.sub(" ", s)
    return re.sub(r"\s+", " ", moi).strip(), moi != s


FILE_DA_XEM_TUYEN = data_path("da_xem_tuyen.json")
GIU_DA_XEM_NGAY = 7


def _khoa_dong(d):
    """Nhận diện 1 khách trong Excel: theo link bài, không có link thì theo SĐT + giờ + nội dung."""
    if thong_bao.co_link_bai(str(d.get("Link bài") or "")):   # link nhóm thì mọi bài trong nhóm giống nhau
        return str(d["Link bài"])
    gio = d.get("Thời gian đăng") or d.get("Thời gian quét")
    goc = f"{d.get('SĐT') or ''}|{gio}|{str(d.get('Nội dung gốc') or '')[:200]}"
    return "nd:" + hashlib.sha1(goc.encode()).hexdigest()


class SoDaXemTuyen:
    """Nhớ khách nào đã gửi qua /tuyen, theo từng tỉnh: {tỉnh: {khoá khách: lúc gửi}}."""

    def __init__(self):
        try:
            with open(FILE_DA_XEM_TUYEN, encoding="utf-8") as f:
                self.d = json.load(f)
        except (OSError, ValueError):
            self.d = {}
        han = time.time() - GIU_DA_XEM_NGAY * 86400
        self.d = {t: {k: v for k, v in ds.items() if v >= han} for t, ds in self.d.items()}

    def da_xem(self, tinh, d):
        return _khoa_dong(d) in self.d.get(tinh, {})

    def danh_dau(self, tinh, cac_dong):
        bay_gio = time.time()
        ds = self.d.setdefault(tinh, {})
        for d in cac_dong:
            ds[_khoa_dong(d)] = bay_gio
        tam = FILE_DA_XEM_TUYEN + ".tmp"
        with open(tam, "w", encoding="utf-8") as f:
            json.dump(self.d, f, ensure_ascii=False)
        os.replace(tam, FILE_DA_XEM_TUYEN)


def _khoi_chi_tiet(d, stt):
    """Chi tiết 1 khách cho /tuyen ... ct. Trả về list: thường 1 phần, bài rất dài thì nhiều phần."""
    e = html.escape
    gio = d.get("Thời gian đăng") or d.get("Thời gian quét")
    di = d.get("Tỉnh đi") or "?"
    den = d.get("Tỉnh đến") or "?"
    dong = [f"<b>{stt}. {e(gio.strftime('%H:%M %d/%m') if gio else '?')} · {e(str(di))} → {e(str(den))}</b>"]
    noi_di, noi_den = d.get("Nơi đi chi tiết"), d.get("Nơi đến chi tiết")
    if noi_di or noi_den:
        dong.append(f"📍 {e(str(noi_di or '?'))} ➜ {e(str(noi_den or '?'))}")
    xe = [str(x) for x in (d.get("Loại xe"), d.get("Thời gian cần")) if x]
    if xe:
        dong.append("🚛 " + e(" · ".join(xe)))
    dong.append(f"📞 <b>{e(str(d['SĐT']))}</b>" if d.get("SĐT") else "📞 không SĐT")
    if d.get("Tên khách"):
        dong.append(f"👤 {e(str(d['Tên khách']))}" + (f" — {e(str(d['Khách cũ?']))}" if d.get("Khách cũ?") not in (None, "", "Mới") else ""))
    nd = re.sub(r"\s+", " ", str(d.get("Nội dung gốc") or "")).strip()
    phan = []
    for i in range(0, len(nd), KY_TU_NOI_DUNG):
        if i:
            phan.append("\n".join(dong))
            dong = []
        dong.append(("" if i else "💬 ") + e(nd[i:i + KY_TU_NOI_DUNG]))
    cuoi = []
    if d.get("Nhóm"):
        cuoi.append(f"👥 {e(str(d['Nhóm']))}")
    if d.get("Link bài"):
        cuoi.append(f'<a href="{e(str(d["Link bài"]), quote=True)}">{"Mở bài viết" if thong_bao.co_link_bai(str(d["Link bài"])) else "Mở nhóm (không có link bài)"}</a>')
    if cuoi:
        dong.append(" · ".join(cuoi))
    return phan + ["\n".join(dong)]


def _dong_ngan(d):
    """1 dòng tóm tắt 1 khách: '17:25 · Đắk Lắk → Bình Dương · 10 tấn · 0966…'"""
    gio = d.get("Thời gian đăng") or d.get("Thời gian quét")
    phan = [gio.strftime("%H:%M %d/%m") if gio else "?",
            f"{d.get('Tỉnh đi') or d.get('Nơi đi chi tiết') or '?'} → {d.get('Tỉnh đến') or d.get('Nơi đến chi tiết') or '?'}"]
    if d.get("Loại xe"):
        phan.append(str(d["Loại xe"]))
    phan.append(f"<b>{d['SĐT']}</b>" if d.get("SĐT") else "không SĐT")
    return " · ".join(html.escape(str(p)) if not p.startswith("<b>") else p for p in phan)


class BotLenh:
    def __init__(self, lay_cfg, dieu_khien, log):
        self.lay_cfg = lay_cfg          # hàm trả về cấu hình hiện tại
        self.dk = dieu_khien            # cửa sổ tool: trang_thai_bot(), lenh_quet()...
        self.log = log
        self._offset = None
        self._da_dat_menu_cho = None    # token đã đăng menu lệnh
        # Các chat KHÁC chủ bot vừa nhắn tới bot (vd: nhóm mới thêm bot vào).
        # Bot đang chạy sẽ "đọc mất" tin của các chat này, nên nhớ lại ở đây để
        # nút "Tự lấy Chat ID" vẫn lấy được. {chat_id: (tên, loại, thời điểm)}
        self.chat_la = {}

    # ---------- vòng lặp ----------
    def chay_mai(self):
        loi_lien_tiep = 0
        while True:
            cfg = self.lay_cfg()
            token, chat_id = thong_bao.lam_sach(cfg.get("telegram_token")), thong_bao.lam_sach(cfg.get("telegram_chat_id"))
            if not (cfg.get("telegram_bat") and token and chat_id):
                time.sleep(10)
                continue
            if token != getattr(self, "_token_cu", None):
                # Đổi sang bot khác: số thứ tự tin nhắn của bot cũ không dùng được nữa
                self._token_cu, self._offset = token, None
            try:
                self._dat_menu(token)
                if self._offset is None:
                    self._bo_tin_cu(token)
                kq = _goi_api(token, "getUpdates", {"timeout": 25, "offset": self._offset or 0,
                                                     "allowed_updates": json.dumps(["message"])})
                loi_lien_tiep = 0
                for u in kq.get("result", []):
                    self._offset = u["update_id"] + 1
                    msg = u.get("message") or {}
                    chat = msg.get("chat") or {}
                    if str(chat.get("id")) != chat_id:
                        # Không nghe lệnh người lạ, nhưng nhớ lại để người dùng lấy Chat ID nhóm
                        ten = chat.get("title") or chat.get("first_name") or ""
                        if str(chat.get("id")) not in self.chat_la:
                            self.log(f"Bot nhận tin từ chat khác: '{ten}' (Chat ID {chat.get('id')}) — "
                                     "không làm theo lệnh. Muốn dùng chat này thì bấm 'Tự lấy Chat ID'.")
                        self.chat_la[str(chat.get("id"))] = (ten, chat.get("type", ""), time.time())
                        continue   # chỉ nghe chủ bot
                    chu = (msg.get("text") or "").strip()
                    if chu.startswith("/"):
                        nguoi = msg.get("from") or {}
                        if chu[1:].split()[:1] and chu[1:].split()[0].split("@")[0].lower() == "id":
                            self._tra_loi(cfg, f"ID Telegram của {html.escape(nguoi.get('first_name') or 'bạn')}: "
                                               f"<code>{nguoi.get('id')}</code>")
                        elif duoc_ra_lenh(cfg, nguoi.get("id")):
                            self._xu_ly(chu, cfg)
                        else:
                            self.log(f"⛔ Từ chối lệnh {chu[:30]} của {nguoi.get('first_name')} (ID {nguoi.get('id')})")
                            self._tra_loi(cfg, "⛔ Bạn chưa được cấp quyền dùng lệnh. Gõ /id rồi gửi số đó cho chủ tool.")
            except urllib.error.HTTPError as e:
                loi_lien_tiep += 1
                if e.code == 409:
                    # Một chương trình khác đang đọc tin của bot (vd: mở 2 tool) — chờ lâu hơn
                    time.sleep(30)
                else:
                    time.sleep(min(60, 5 * loi_lien_tiep))
            except Exception:
                loi_lien_tiep += 1
                time.sleep(min(60, 5 * loi_lien_tiep))

    def _bo_tin_cu(self, token):
        """Lúc mới mở tool: bỏ qua lệnh gửi từ khi tool còn tắt, tránh chạy lại lệnh cũ."""
        kq = _goi_api(token, "getUpdates", {"offset": -1, "timeout": 0})
        ds = kq.get("result", [])
        self._offset = ds[-1]["update_id"] + 1 if ds else 0

    def _dat_menu(self, token):
        """Đăng danh sách lệnh để Telegram hiện nút Menu / gợi ý khi gõ '/'."""
        if self._da_dat_menu_cho == token:
            return
        lenh = [{"command": t, "description": m[:256]} for t, m in DANH_SACH_LENH]
        try:
            _goi_api(token, "setMyCommands", {"commands": json.dumps(lenh, ensure_ascii=False)}, timeout=20)
            self._da_dat_menu_cho = token
        except Exception:
            pass

    # ---------- xử lý lệnh ----------
    def _tra_loi(self, cfg, noi_dung):
        ok, _ = thong_bao.gui_telegram(cfg["telegram_token"], cfg["telegram_chat_id"], noi_dung)
        return ok

    def _xu_ly(self, chu, cfg):
        lenh, _, tham_so = chu[1:].partition(" ")
        lenh = lenh.split("@")[0].lower()   # "/trangthai@ten_bot" trong nhóm
        self.log(f"📩 Telegram: /{lenh} {tham_so}".rstrip())
        try:
            if lenh in ("lenh", "start", "help"):
                self._tra_loi(cfg, noi_dung_lenh())
            elif lenh == "trangthai":
                self._tra_loi(cfg, self.dk.trang_thai_bot())
            elif lenh == "cauhinh":
                self._gui_danh_sach(cfg, "", [[d] for d in noi_dung_cau_hinh(cfg).split("\n")])
            elif lenh == "quet":
                self._tra_loi(cfg, self.dk.lenh_quet())
            elif lenh == "batdau":
                self._tra_loi(cfg, self.dk.lenh_bat_dau())
            elif lenh == "dung":
                self._tra_loi(cfg, self.dk.lenh_dung())
            elif lenh == "file":
                self._lenh_file(cfg, tham_so)
            elif lenh == "homnay":
                self._lenh_hom_nay(cfg)
            elif lenh == "tuyen":
                self._lenh_tuyen(cfg, tham_so)
            else:
                self._tra_loi(cfg, f"Không hiểu lệnh /{html.escape(lenh)}.\n\n" + noi_dung_lenh())
        except Exception as e:
            self._tra_loi(cfg, f"⚠ Lỗi khi chạy lệnh: {html.escape(str(e))}")

    def _lenh_file(self, cfg, tham_so=""):
        tham_so, chi_tiet = tach_co_chi_tiet(tham_so)
        du, phut = tach_khoang_thoi_gian(tham_so)
        if du:   # gõ sai thì hỏi lại, không gửi nhầm cả danh sách rồi tính là đã xem
            self._tra_loi(cfg, "Không hiểu khoảng thời gian. Ví dụ:\n"
                               "<code>/file</code> (mọi bài chưa gửi)\n"
                               "<code>/file 30</code> (30 phút qua) · <code>/file 2h</code> · <code>/file 3h20</code>\n"
                               "Thêm <code>ct</code> để xem chi tiết: <code>/file 2h ct</code>")
            return
        tu = datetime.now() - timedelta(minutes=phut) if phut else None
        cho = gui_dinh_ky.so_bai_cho()
        if not cho:
            self._tra_loi(cfg, "Không có bài mới nào chưa gửi. Gõ /homnay để nhận file toàn bộ khách hôm nay.")
            return
        if tu and not gui_dinh_ky.so_bai_cho(tu):
            self._tra_loi(cfg, f"{doc_so_phut(phut)} qua không có bài nào chưa gửi. "
                               f"Còn {cho} bài cũ hơn chưa gửi — gõ /file để lấy hết.")
            return
        cfg = dict(cfg, telegram_gui_file=True)
        cac_bai = gui_dinh_ky.gui_neu_den_gio(cfg, self.log, ep=True, tu=tu)
        if tu and not cac_bai:
            self._tra_loi(cfg, "⚠ Chưa gửi được file, các bài vẫn còn trong danh sách chờ. Hãy gõ lại lệnh.")
        if cac_bai:   # liệt kê đúng những bài nằm trong file vừa gửi
            dong = sorted((luu_tru._bai_sang_dong(b) for b in cac_bai), key=luu_tru._khoa_sap_xep, reverse=True)
            tieu_de = f"📋 <b>{len(dong)} khách trong file vừa gửi</b>"
            if tu:
                con = gui_dinh_ky.so_bai_cho()
                tieu_de += f" ({doc_so_phut(phut)} qua" + (f", còn {con} bài khác chưa gửi" if con else "") + ")"
            if chi_tiet:
                self._gui_danh_sach(cfg, tieu_de, [_khoi_chi_tiet(d, i) for i, d in enumerate(dong, 1)], "\n\n")
            else:
                self._gui_danh_sach(cfg, tieu_de + "\n", [[_dong_ngan(d)] for d in dong])

    def _gui_file_dong(self, cfg, cac_dong, ten_file, chu_thich):
        os.makedirs(THU_MUC_TAM, exist_ok=True)
        f = os.path.join(THU_MUC_TAM, ten_file)
        f = luu_tru.tao_file_tu_dong(f, cac_dong)
        try:
            ok, loi = thong_bao.gui_file_telegram(cfg["telegram_token"], cfg["telegram_chat_id"], f, chu_thich)
            if not ok:
                self._tra_loi(cfg, f"⚠ Không gửi được file: {html.escape(loi)}")
            return ok
        finally:
            try:
                os.remove(f)
            except OSError:
                pass

    def _lenh_hom_nay(self, cfg):
        hom_nay = datetime.now().date()
        dong = [d for d in luu_tru.doc_tat_ca(cfg["file_excel"])
                if (luu_tru._khoa_sap_xep(d) or datetime.min).date() == hom_nay and not luu_tru.la_dang_lai(d)]
        if not dong:
            self._tra_loi(cfg, "Hôm nay chưa có khách cần xe nào.")
            return
        co_sdt = sum(1 for d in dong if d.get("SĐT"))
        self._gui_danh_sach(cfg, f"📋 <b>{len(dong)} khách cần xe hôm nay</b> ({co_sdt} có SĐT)\n",
                            [[_dong_ngan(d)] for d in dong])
        self._gui_file_dong(cfg, dong, f"khach_hom_nay_{datetime.now():%Y%m%d_%H%M}.xlsx",
                            f"📋 <b>{len(dong)} khách cần xe hôm nay</b> ({co_sdt} có SĐT)")

    def _gui_danh_sach(self, cfg, tieu_de, cac_muc, cach="\n"):
        """Gửi HẾT danh sách, tự tách thành nhiều tin khi dài quá giới hạn Telegram.

        Mỗi mục là list các phần chữ. Trả về tập vị trí những mục đã gửi trọn vẹn.
        """
        tin = [([tieu_de] if tieu_de else [], set())]
        for i, muc in enumerate(cac_muc):
            for phan in muc:
                if tin[-1][0] and sum(len(p) + len(cach) for p in tin[-1][0]) + len(phan) > KY_TU_MOI_TIN:
                    tin.append(([], set()))
                tin[-1][0].append(phan)
                tin[-1][1].add(i)
        loi = set()
        for cac_phan, vi_tri in tin:
            if not self._tra_loi(cfg, cach.join(cac_phan)):
                loi |= vi_tri
        return set(range(len(cac_muc))) - loi

    def _lenh_tuyen(self, cfg, tham_so):
        tham_so, chi_tiet = tach_co_chi_tiet(tham_so)
        tham_so, xem_ca_cu = tach_co_tat_ca(tham_so)
        ten_tinh, phut = tach_khoang_thoi_gian(tham_so)
        tinh = loc_bai.tim_tinh(ten_tinh)
        if not tinh:
            self._tra_loi(cfg, "Gõ kèm tên tỉnh, có thể thêm khoảng thời gian, ví dụ:\n"
                               "<code>/tuyen Thanh Hoá</code> (48 giờ qua)\n"
                               "<code>/tuyen Ha Noi 30</code> (30 phút qua)\n"
                               "<code>/tuyen HCM 1h20p</code> hoặc <code>/tuyen HCM 80p</code>\n"
                               "Thêm <code>ct</code> để xem chi tiết: <code>/tuyen Ha Noi 30 ct</code>\n"
                               "Khách đã xem sẽ được ẩn; thêm <code>all</code> để xem lại cả khách đã xem.")
            return
        if phut is None:
            phut = 48 * 60
        khoang = doc_so_phut(phut)
        tu = datetime.now() - timedelta(minutes=phut)
        dong = [d for d in luu_tru.doc_tat_ca(cfg["file_excel"])
                if tinh in (d.get("Tỉnh đi"), d.get("Tỉnh đến")) and (luu_tru._khoa_sap_xep(d) or datetime.min) >= tu
                and not luu_tru.la_dang_lai(d)]
        so_da_xem = SoDaXemTuyen()
        bo_qua = 0
        if not xem_ca_cu:
            con = [d for d in dong if not so_da_xem.da_xem(tinh, d)]
            bo_qua, dong = len(dong) - len(con), con
        goi_y_all = (f" (đã ẩn {bo_qua} khách đã xem — thêm <code>all</code> để xem lại)" if bo_qua else "")
        if not dong:
            self._tra_loi(cfg, f"{khoang} qua không có khách {'mới ' if bo_qua else ''}nào đi/đến "
                               f"<b>{html.escape(tinh)}</b>{goi_y_all}.")
            return
        di = sum(1 for d in dong if d.get("Tỉnh đi") == tinh)
        tieu_de = (f"📍 <b>{html.escape(tinh)}</b> — {len(dong)} khách {'mới ' if bo_qua else ''}trong {khoang} qua "
                   f"({di} đi từ, {len(dong) - di} đến){goi_y_all}")
        if chi_tiet:
            da_hien = self._gui_danh_sach(cfg, tieu_de, [_khoi_chi_tiet(d, i) for i, d in enumerate(dong, 1)], "\n\n")
        else:
            da_hien = self._gui_danh_sach(cfg, tieu_de + "\n", [[_dong_ngan(d)] for d in dong])
        ok_file = self._gui_file_dong(cfg, dong, f"tuyen_{datetime.now():%Y%m%d_%H%M}.xlsx",
                                      f"Khách đi/đến {html.escape(tinh)} trong {khoang} qua ({len(dong)} khách)")
        # Gửi được file = đã nhận đủ; chỉ gửi được tin = đã xem những khách hiện trong tin
        da_gui = dong if ok_file else [d for i, d in enumerate(dong) if i in da_hien]
        if da_gui:
            so_da_xem.danh_dau(tinh, da_gui)
