"""
Lọc bài "cần xe" và tách thông tin: SĐT, tuyến đi - đến, loại xe, thời gian.

Mọi so khớp từ khoá đều làm trên chữ đã bỏ dấu + viết thường, nên người đăng
viết "can xe", "Cần Xe" hay "CẦN XE" đều bắt được.
"""
import re
import unicodedata


def bo_dau(s):
    s = unicodedata.normalize("NFD", s or "")
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return s.replace("đ", "d").replace("Đ", "D").lower()


def _chuan_hoa(s):
    return re.sub(r"\s+", " ", bo_dau(s)).strip()


def _co_cum(van_ban, cum):
    """Cụm từ xuất hiện như từ trọn vẹn (để 'xe ve' không khớp trong 'xe vef...')."""
    cum = _chuan_hoa(cum)
    if not cum:
        return False
    return re.search(r"(?<![a-z0-9])" + re.escape(cum) + r"(?![a-z0-9])", van_ban) is not None


def phan_loai(noi_dung, tu_khoa_can, tu_khoa_loai):
    """Trả về (loại, từ_khoá):
         ("can_xe", k) : khách cần xe
         ("loai", k)   : bài nhà xe / tài xế quảng cáo (dính từ loại trừ)
         ("khac", "")  : không có từ khoá nào
    """
    vb = _chuan_hoa(noi_dung)
    for k in tu_khoa_loai:
        if _co_cum(vb, k):
            return "loai", k
    for k in tu_khoa_can:
        if _co_cum(vb, k):
            return "can_xe", k
    return "khac", ""


def la_bai_can_xe(noi_dung, tu_khoa_can, tu_khoa_loai):
    """Trả về (có_khớp, từ_khoá_khớp)."""
    loai, k = phan_loai(noi_dung, tu_khoa_can, tu_khoa_loai)
    return loai == "can_xe", (k if loai == "can_xe" else "")


def nen_xem_lai(pt):
    """Bài không có từ khoá nhưng có SĐT + tuyến -> có thể là khách viết kiểu lạ.

    `pt` là kết quả phan_tich(). Cần có SĐT và: đủ 2 tỉnh, hoặc đủ nơi đi + nơi đến.
    """
    if not pt.get("sdt"):
        return False
    return bool((pt.get("tinh_di") and pt.get("tinh_den")) or (pt.get("noi_di") and pt.get("noi_den")))


# ---------------- Tách thông tin ----------------

_RE_SDT = re.compile(r"(?<!\d)(?:\+?84|0)(?:[\s.\-]?\d){9}(?!\d)")


def tach_sdt(noi_dung):
    kq = []
    for m in _RE_SDT.finditer(noi_dung or ""):
        so = re.sub(r"\D", "", m.group())
        if so.startswith("84"):
            so = "0" + so[2:]
        if len(so) == 10 and so[1] in "35789" and so not in kq:
            kq.append(so)
    return kq


# Chữ nối giữa nơi đi và nơi đến. Dấu "-" để riêng: nó còn dùng trong
# "Ngũ Hành Sơn - Đà Nẵng", "70 - 80 mm"... nên chỉ tin khi 2 bên đều là tỉnh.
_NOI_CHU = r"(?:đi|về|ra|vào|đến|tới|lên|xuống|=>|->|→|>)"
_NOI_GACH = r"(?:-|–|—)"
# Chỗ kết thúc tên nơi đến
_RE_KET = re.compile(
    r"\n|[.;!?(]|,?\s*\b(?:alo|al|lh|liên hệ|sđt|sdt|đt|dt|call|zalo|giá|cần|chiều|sáng|tối|trưa|ngày|hôm|mai|gấp"
    r"|bác|ai|cho|ace|ae|anh em|nhà xe|xe nào|cảm ơn|thanks|em cần|trọng lượng|hàng|cước|giá cước|ib|inbox)\b|\d{4}",
    re.I,
)
# Chỗ bắt đầu tên nơi đi (lấy phần đứng SAU dấu hiệu cuối cùng)
_RE_DAU = re.compile(r"\b(?:cần|tìm|thuê)(?:\s+gấp)?(?:\s+(?:1|một))?\s+xe\b|\btừ\b|\bchạy\b|\btuyến\b|\btại\b|\bở\b|\bbốc\b(?:\s+hàng)?|\blấy\s+hàng\b|:|\n", re.I)
# Tên đường hay bị nhầm thành địa điểm ("đi đường Hồ Chí Minh" không phải đi TP.HCM)
_RE_TEN_DUONG = re.compile(
    r"(?:\bđi\s+)?(?:\btheo\s+)?\bđường\s+(?:mòn\s+)?(?:hồ\s+chí\s+min[hn]|hồ\s+chí\s+mình|hcm)\b"
    r"|\b(?:quốc\s+lộ|ql)\s*\d+[a-z]?\b|\bcao\s+tốc\b",
    re.I,
)
_RE_TU = re.compile(r"\btừ\s+([^\n]{2,60}?)\s+" + _NOI_CHU + r"\s+", re.I)
_RE_BOC_GIAO = re.compile(
    r"\b(?:bốc|lấy|đóng)(?:\s+hàng)?\s+(?:tại|ở)?\s*([^\n]{2,60}?)[\s,]+(?:giao|trả|xuống|hạ)(?:\s+hàng)?\s+(?:tại|ở|về|đến|cho)?\s*",
    re.I,
)


# Không phải địa điểm: chỉ dùng để bỏ cặp "nơi đi / nơi đến" mà cả 2 bên đều không có tỉnh nào
_RE_TUYEN_RAC = re.compile(
    r"khuyến mãi|tận nơi|tận nhà|\bnhanh\b|hoá đơn|hóa đơn|\bvat\b|\btriệu\b|cuối tuần|nội thành|liền và"
    r"|^(?:sáng|trưa|chiều|tối|giờ|tải ghép|chuyển)\s*\|", re.I)


def _cat_phai(s):
    m = _RE_KET.search(s)
    return s[:m.start()] if m else s


def _cat_trai(s):
    vt = 0
    for m in _RE_DAU.finditer(s):
        vt = m.end()
    return s[vt:]


_RE_DAU_THUA = re.compile(
    r"^(?:\d+m\d+\b|\d+(?:[.,]\d+)?\s*(?:m|mét|met|tấn|tan|t|tạ|khối|khoi|feet|ft)\b"
    r"|thùng\s+\S+|mui\s+bạt|container|cont|đầu\s+kéo|xe\s+\S+"
    r"|gấp|sáng\s+mai|chiều\s+mai|tối\s+mai|hôm\s+nay|tối\s+nay|chiều\s+nay|sáng\s+nay)\s*",
    re.I,
)


def _don_dia_diem(s):
    s = re.sub(r"\s+", " ", s).strip(" ,.:-")
    # Bỏ phần "8m thùng bạt", "15 tấn", "sáng mai"... dính ở đầu tên địa điểm.
    while True:
        s2 = _RE_DAU_THUA.sub("", s).strip(" ,.:-")
        if s2 == s:
            return s
        s = s2


def _ung_vien(vb, noi):
    """Mọi cặp (nơi đi, nơi đến) quanh các chữ nối `noi` trong văn bản."""
    mau = r"\s*" + noi + r"\s*" if noi == _NOI_GACH else r"\s" + noi + r"\s"
    for m in re.finditer(mau, vb, re.I):
        trai = _don_dia_diem(_cat_trai(vb[max(0, m.start() - 60):m.start()]))
        phai = _don_dia_diem(_cat_phai(vb[m.end():m.end() + 70]))
        if len(phai) < 2:
            continue
        if len(trai) < 2:
            # "cần xe về Hà Nội": không có nơi đi, vẫn giữ nơi đến nếu là tỉnh
            if tim_tinh(phai):
                yield "", phai, "", tim_tinh(phai)
            continue
        yield trai, phai, tim_tinh(trai), tim_tinh(phai)


def tach_tuyen(noi_dung):
    """'... từ Minh Sơn, Thanh Hoá đi Vũ Quang, Hà Tĩnh' -> ('Minh Sơn, Thanh Hoá', 'Vũ Quang, Hà Tĩnh')."""
    vb = re.sub(r"[ \t]+", " ", noi_dung or "")
    vb = re.sub(r"\s+,", ",", vb)
    vb = _RE_TEN_DUONG.sub(" ", vb)
    vb = re.sub(r"[ \t]+", " ", vb)

    # 1) "từ X đi Y"   2) "bốc hàng tại X giao Y"
    for re_mau in (_RE_TU, _RE_BOC_GIAO):
        m = re_mau.search(vb)
        if m:
            di = _don_dia_diem(m.group(1))
            den = _don_dia_diem(_cat_phai(vb[m.end():m.end() + 70]))
            if len(di) >= 2 and len(den) >= 2:
                return di, den

    def hop_le(x):
        # Đoán từ chữ nối chung chung dễ ra rác: "10", "6h30", hay cả một câu dài
        x = x.strip()
        # Dài quá 6 chữ thường là cả câu; nhưng liệt kê nhiều nơi có tên tỉnh ("Cam Vũ, Cam Thủy, Cam Lộ,
        # Quảng Trị") thì vẫn nhận, tối đa 12 chữ.
        so_chu = len(x.split())
        return bool(x) and re.search(r"[^\W\d_]", x) is not None and (so_chu <= 6 or (so_chu <= 12 and tim_tinh(x))) \
            and not re.fullmatch(r"[\d\s:hHgG'.]+(?:phút)?", x) and not re.search(r"\b\d{1,2}h\d{0,2}\b", x)

    def lam_sach(u):
        trai, phai, ti, td = u
        # 2 mục cuối: bên đó có ghi rõ TÊN TỈNH không (xét trên chữ gốc, trước khi bỏ phần rác)
        return (trai if hop_le(trai) else "", phai if hop_le(phai) else "", ti, td,
                bool(_tim(trai, _TINH_KD)), bool(_tim(phai, _TINH_KD)))

    chu = [lam_sach(u) for u in _ung_vien(vb, _NOI_CHU)]
    # không tỉnh nào thì phải đủ 2 bên và không phải chữ quảng cáo
    chu = [u for u in chu if u[2] or u[3] or (u[0] and u[1] and not _RE_TUYEN_RAC.search(u[0] + " | " + u[1]))]
    # Dấu gạch hay nối huyện với tỉnh ("Diễn Châu - Nghệ An"): chỉ tin khi 2 bên đều ghi rõ tên tỉnh
    gach = [u for u in _ung_vien(vb, _NOI_GACH) if _tim(u[0], _TINH_KD) and _tim(u[1], _TINH_KD)]
    # Tên tỉnh đáng tin hơn tên huyện, nên mỗi mức đều xét tên tỉnh trước
    for ds in ([u for u in chu if u[4] and u[5]],                    # "X đi Y" đủ tên 2 tỉnh
               gach,                                                 # "X - Y" đủ tên 2 tỉnh
               [u for u in chu if u[2] and u[3] and u[0] and u[1]],  # "X đi Y", nhờ tên huyện mới đủ
               [u for u in chu if u[4] or u[5]],                     # có tên tỉnh 1 bên
               [u for u in chu if u[2] or u[3]],
               chu):
        if ds:
            return ds[0][0], ds[0][1]
    return "", ""


_RE_TAI_TRONG = re.compile(r"\b(?:\d+\s*chân|\d+m\d+|\d+(?:[.,]\d+)?\s*(?:m|mét|met|tấn|tan|t|tạ|khối|khoi|feet|ft))\b", re.I)
_LOAI_THUNG = [
    "thùng bạt", "mui bạt", "thùng kín", "thùng lửng", "thùng lạnh", "đông lạnh",
    "container", "cont", "đầu kéo", "sơ mi", "mooc", "rơ moóc", "xe cẩu", "xe ben",
    "xe ba gác", "xe bán tải", "xe van", "xe tải", "xe lồng", "xe nâng",
]


def tach_loai_xe(noi_dung):
    vb = noi_dung or ""
    vb_kd = bo_dau(vb)
    phan = []
    m = _RE_TAI_TRONG.search(vb)
    if m:
        phan.append(m.group(0).strip())
    for t in _LOAI_THUNG:
        if _co_cum(vb_kd, t) and t not in phan:
            phan.append(t)
            break
    return " ".join(phan)


_THOI_GIAN = [
    "gấp", "ngay bây giờ", "bây giờ", "hôm nay", "sáng nay", "trưa nay", "chiều nay", "tối nay",
    "sáng mai", "trưa mai", "chiều mai", "tối mai", "ngày mai", "mai", "ngày kia",
]
_RE_NGAY = re.compile(r"\b(\d{1,2}[/\-]\d{1,2}(?:[/\-]\d{2,4})?)\b")


def tach_thoi_gian(noi_dung):
    vb_kd = _chuan_hoa(noi_dung)
    for t in _THOI_GIAN:
        if _co_cum(vb_kd, t):
            return t
    m = _RE_NGAY.search(noi_dung or "")
    return m.group(1) if m else ""


# Tên tỉnh theo cách người đăng hay viết (63 tỉnh cũ — trên các nhóm xe vẫn
# viết theo tên cũ, giữ nguyên để lọc được chi tiết). Khoá: tên chuẩn hiển thị.
_TINH = {
    "Hà Nội": ["hà nội", "hn"], "TP.HCM": ["hồ chí minh", "hcm", "tphcm", "tp hcm", "sài gòn", "sg"],
    "Hải Phòng": ["hải phòng"], "Đà Nẵng": ["đà nẵng"], "Cần Thơ": ["cần thơ"],
    "Hà Giang": ["hà giang"], "Cao Bằng": ["cao bằng"], "Bắc Kạn": ["bắc kạn", "bắc cạn"],
    "Tuyên Quang": ["tuyên quang"], "Lào Cai": ["lào cai"], "Điện Biên": ["điện biên"],
    "Lai Châu": ["lai châu"], "Sơn La": ["sơn la"], "Yên Bái": ["yên bái"], "Hoà Bình": ["hoà bình", "hòa bình"],
    "Thái Nguyên": ["thái nguyên"], "Lạng Sơn": ["lạng sơn"], "Quảng Ninh": ["quảng ninh"],
    "Bắc Giang": ["bắc giang"], "Phú Thọ": ["phú thọ"], "Vĩnh Phúc": ["vĩnh phúc"], "Bắc Ninh": ["bắc ninh"],
    "Hải Dương": ["hải dương"], "Hưng Yên": ["hưng yên"], "Thái Bình": ["thái bình"], "Hà Nam": ["hà nam"],
    "Nam Định": ["nam định"], "Ninh Bình": ["ninh bình"], "Thanh Hoá": ["thanh hoá", "thanh hóa"],
    "Nghệ An": ["nghệ an"], "Hà Tĩnh": ["hà tĩnh"], "Quảng Bình": ["quảng bình"], "Quảng Trị": ["quảng trị"],
    "Huế": ["thừa thiên huế", "huế"], "Quảng Nam": ["quảng nam"], "Quảng Ngãi": ["quảng ngãi"],
    "Bình Định": ["bình định"], "Phú Yên": ["phú yên"], "Khánh Hoà": ["khánh hoà", "khánh hòa", "nha trang"],
    "Ninh Thuận": ["ninh thuận"], "Bình Thuận": ["bình thuận"], "Kon Tum": ["kon tum", "kontum"],
    "Gia Lai": ["gia lai"], "Đắk Lắk": ["đắk lắk", "đắc lắc", "daklak"], "Đắk Nông": ["đắk nông", "đăk nông"],
    "Lâm Đồng": ["lâm đồng", "đà lạt"], "Bình Phước": ["bình phước"], "Tây Ninh": ["tây ninh"],
    "Bình Dương": ["bình dương"], "Đồng Nai": ["đồng nai"], "Bà Rịa - Vũng Tàu": ["bà rịa", "vũng tàu", "brvt"],
    "Long An": ["long an"], "Tiền Giang": ["tiền giang"], "Bến Tre": ["bến tre"], "Trà Vinh": ["trà vinh"],
    "Vĩnh Long": ["vĩnh long"], "Đồng Tháp": ["đồng tháp"], "An Giang": ["an giang"], "Kiên Giang": ["kiên giang"],
    "Hậu Giang": ["hậu giang"], "Sóc Trăng": ["sóc trăng"], "Bạc Liêu": ["bạc liêu"], "Cà Mau": ["cà mau"],
}
_TINH_KD = [(ten, _chuan_hoa(b)) for ten, ds in _TINH.items() for b in ds]

# Huyện / thành phố / khu hay gặp -> tỉnh. Chỉ xét khi không thấy tên tỉnh nào. Bỏ các tên trùng
# ở nhiều tỉnh (Châu Thành, Hoàng Mai, Thuận An, Đồng Văn, Tân An...) để không đoán sai.
_DIA_DANH = {
    "Hà Nội": "đông anh, gia lâm, long biên, thanh trì, thường tín, phú xuyên, hoài đức, quốc oai, thạch thất, hoà lạc, "
              "chương mỹ, thanh oai, hà đông, sóc sơn, nội bài, mê linh, đan phượng, ba vì, cầu giấy, từ liêm, vạn điểm, thăng long",
    "TP.HCM": "thủ đức, củ chi, hóc môn, bình chánh, nhà bè, cần giờ, gò vấp, bình tân",
    "Hải Phòng": "thuỷ nguyên, kiến an, vĩnh bảo", "Đà Nẵng": "đnang, liên chiểu, hoà khánh, hoà vang",
    "Quảng Ninh": "hạ long, cẩm phả, uông bí, móng cái, đông triều, mạo khê, bãi cháy, vân đồn, quảng yên",
    "Bắc Ninh": "từ sơn, quế võ, yên phong", "Bắc Giang": "lục ngạn, lục nam, việt yên",
    "Hưng Yên": "phố nối, mỹ hào, văn lâm", "Hải Dương": "chí linh, kinh môn", "Vĩnh Phúc": "vĩnh yên, phúc yên, bình xuyên, vĩnh tường",
    "Phú Thọ": "việt trì", "Lạng Sơn": "tân thanh, cốc nam, hữu lũng", "Lào Cai": "sapa, sa pa", "Sơn La": "mộc châu",
    "Hà Nam": "phủ lý, duy tiên", "Nam Định": "hải hậu, giao thuỷ, nghĩa hưng, ý yên", "Ninh Bình": "nho quan, tam điệp, gia viễn, kim sơn",
    "Thanh Hoá": "bỉm sơn, sầm sơn, nghi sơn, nga sơn, nông cống, thọ xuân, hậu lộc, hoằng hoá, tĩnh gia, cẩm thuỷ, ngọc lặc",
    "Nghệ An": "vinh, cửa lò, diễn châu, quỳnh lưu, đô lương, yên thành, tân kỳ, thanh chương, nam đàn, nghi lộc, quỳ hợp, nghĩa đàn",
    "Hà Tĩnh": "kỳ anh, kì anh, hồng lĩnh, vũng áng, hương khê, can lộc, đức thọ, cẩm xuyên, thạch hà, nghi xuân, hương sơn, vũ quang",
    "Quảng Bình": "đồng hới, ba đồn, quy đạt, lệ thuỷ, bố trạch", "Quảng Trị": "đông hà, lao bảo, la bảo, vĩnh linh",
    "Quảng Nam": "hội an, tam kỳ, chu lai, điện bàn", "Quảng Ngãi": "dung quất",
    "Bình Định": "quy nhơn, qui nhơn, diêu trì, phú tài, phù cát, phú cát, phù mỹ, tuy phước, hoài nhơn",
    "Phú Yên": "tuy hoà", "Khánh Hoà": "ninh hoà, cam ranh", "Ninh Thuận": "phan rang", "Bình Thuận": "phan thiết, vĩnh hảo",
    "Gia Lai": "pleiku, an khê, chư sê", "Đắk Lắk": "đak lak, đăk lăk, buôn ma thuột, buôn mê thuột, bmt", "Đắk Nông": "gia nghĩa",
    "Lâm Đồng": "bảo lộc, đức trọng", "Bình Phước": "đồng xoài, chơn thành", "Tây Ninh": "mộc bài",
    "Bình Dương": "dĩ an, bến cát, tân uyên, lái thiêu, thủ dầu một",
    "Đồng Nai": "biên hoà, long thành, nhơn trạch, trảng bom, long khánh, trị an, la ngà, định quán, vĩnh cửu",
    "Long An": "bến lức, đức hoà, cần giuộc", "Tiền Giang": "mỹ tho", "Đồng Tháp": "cao lãnh, sa đéc",
    "An Giang": "long xuyên, châu đốc", "Kiên Giang": "rạch giá, phú quốc, vĩnh thuận",
    "Sóc Trăng": "vĩnh châu", "Bạc Liêu": "vĩnh lợi",   # các huyện "Vĩnh …" dễ nhầm với TP Vinh khi viết không dấu
}
_DIA_DANH_KD = [(ten, _chuan_hoa(b)) for ten, ds in _DIA_DANH.items() for b in ds.split(",")]


def tim_tinh(dia_diem):
    """'Minh Sơn, Thanh Hoá' -> 'Thanh Hoá'; 'Cẩm Phả' -> 'Quảng Ninh'. Không biết -> ''."""
    return _tim(dia_diem, _TINH_KD) or _tim(dia_diem, _DIA_DANH_KD)


# Tên chỉ đúng khi viết đúng dấu: "Vinh" (TP thuộc Nghệ An) khác "Vĩnh" (Vĩnh Lộc, Vĩnh Linh...).
# So khớp làm trên chữ đã bỏ dấu nên cả hai đều thành "vinh"; với những tên này phải xem lại chữ gốc.
_PHAI_DUNG_DAU = {"vinh": re.compile(r"(?<![^\W\d_])vinh(?![^\W\d_])")}


# Không thêm "vĩnh lộc" (huyện ở Thanh Hoá, cũng là KCN ở TP.HCM) và "vĩnh hưng" (Long An, cũng là phường
# ở Hà Nội): trùng tên nhiều nơi, để "không rõ" còn hơn đoán sai.


def _tim(dia_diem, bang):
    """Có nhiều tên thì lấy tên đứng sau cùng (cấp tỉnh hay viết cuối); cùng chỗ thì lấy tên dài hơn."""
    vb = _chuan_hoa(dia_diem)
    goc = unicodedata.normalize("NFC", dia_diem or "").lower()
    tot, vi_tri, dai = "", -1, 0
    for ten, bien in bang:
        kiem_dau = _PHAI_DUNG_DAU.get(bien)
        if kiem_dau and not kiem_dau.search(goc):
            continue   # chỉ có "Vĩnh ..." chứ không có "Vinh"
        for m in re.finditer(r"(?<![a-z0-9])" + re.escape(bien) + r"(?![a-z0-9])", vb):
            if m.start() > vi_tri or (m.start() == vi_tri and len(bien) > dai):
                tot, vi_tri, dai = ten, m.start(), len(bien)
    return tot


def phan_tich(noi_dung):
    di, den = tach_tuyen(noi_dung)
    return {
        "sdt": ", ".join(tach_sdt(noi_dung)),
        "tinh_di": tim_tinh(di),
        "tinh_den": tim_tinh(den),
        "noi_di": di,
        "noi_den": den,
        "loai_xe": tach_loai_xe(noi_dung),
        "thoi_gian": tach_thoi_gian(noi_dung),
    }


# ---------------- Thời gian đăng bài ----------------
# Facebook ghi thời gian tương đối ("18 phút", "Hôm qua lúc 14:30"...). Đổi ra
# ngày giờ cụ thể theo thời điểm quét. "3 giờ" chỉ chính xác tới cỡ 1 giờ.

_THU = {"thứ hai": 0, "thứ ba": 1, "thứ tư": 2, "thứ năm": 3, "thứ sáu": 4, "thứ bảy": 5, "chủ nhật": 6,
        "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6}
_THANG_EN = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], start=1)}


def _gio_phut(s):
    """'14:30', '2:30 PM' -> (14, 30). Không có -> None."""
    m = re.search(r"(\d{1,2}):(\d{2})\s*([ap]m)?", s, re.I)
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    if m.group(3):
        h = h % 12 + (12 if m.group(3).lower() == "pm" else 0)
    return h, mi


def doc_thoi_gian_dang(chu, bay_gio=None):
    """Đổi chữ thời gian của Facebook ra datetime. Không hiểu được -> None."""
    from datetime import datetime, timedelta
    bay_gio = (bay_gio or datetime.now()).replace(second=0, microsecond=0)
    s = re.sub(r"\s+", " ", (chu or "")).strip().lower()
    if not s:
        return None
    if s in ("vừa xong", "just now", "now"):
        return bay_gio

    s = re.sub(r"^(\d+)\s*(minute|hour|day|week)s?( ago)?$", lambda k: k.group(1) + k.group(2)[0], s)
    m = re.fullmatch(r"(\d+)\s*(phút|giờ|ngày|tuần|m|min|mins|h|hr|hrs|d|w)", s)
    if m:
        n, dv = int(m.group(1)), m.group(2)
        buoc = {"phút": "minutes", "m": "minutes", "min": "minutes", "mins": "minutes",
                "giờ": "hours", "h": "hours", "hr": "hours", "hrs": "hours",
                "ngày": "days", "d": "days", "tuần": "weeks", "w": "weeks"}[dv]
        return bay_gio - timedelta(**{buoc: n})

    gp = _gio_phut(s) or (0, 0)
    if s.startswith(("hôm qua", "yesterday")):
        return (bay_gio - timedelta(days=1)).replace(hour=gp[0], minute=gp[1])

    ngay = thang = nam = None
    m = re.search(r"(\d{1,2})\s+tháng\s+(\d{1,2})(?:[, ]+(?:năm\s+)?(\d{4}))?", s)
    if m:
        ngay, thang, nam = int(m.group(1)), int(m.group(2)), m.group(3)
    else:
        m = re.search(r"([a-z]+)\s+(\d{1,2})(?:,\s*(\d{4}))?", s)
        if m and m.group(1) in _THANG_EN:
            ngay, thang, nam = int(m.group(2)), _THANG_EN[m.group(1)], m.group(3)
    if ngay:
        try:
            kq = datetime(int(nam) if nam else bay_gio.year, thang, ngay, gp[0], gp[1])
        except ValueError:
            return None
        if not nam and kq > bay_gio + timedelta(days=1):
            kq = kq.replace(year=kq.year - 1)   # "28 tháng 12" đọc vào tháng 1 năm sau
        return kq

    # Chỉ có thứ, không có ngày tháng ("Thứ hai lúc 14:30"). Phải xét SAU ngày tháng: dạng đầy đủ
    # "Thứ Năm, 3 Tháng 12, 2026 lúc 19:04" cũng bắt đầu bằng thứ nhưng có thể là hôm nay.
    for ten, thu in _THU.items():
        if s.startswith(ten):
            lui = (bay_gio.weekday() - thu) % 7 or 7
            return (bay_gio - timedelta(days=lui)).replace(hour=gp[0], minute=gp[1])
    return None
