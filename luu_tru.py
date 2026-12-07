"""Lưu kết quả ra Excel và nhớ những bài đã gặp để không báo trùng.

File Excel luôn được sắp theo THỜI GIAN ĐĂNG, bài mới đăng nằm trên cùng
(bài không đọc được giờ đăng thì xếp theo giờ quét). Mỗi lần ghi, tool đọc
toàn bộ dòng cũ, thêm bài mới, sắp lại rồi ghi ra — Trạng thái / Ghi chú
người dùng đã nhập đi theo dòng của nó nên không bị lệch.
"""
import json
import os
import re
import shutil
import time
from collections import Counter
from datetime import datetime

from openpyxl import Workbook, load_workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

import loc_bai
from paths import DA_QUET_FILE

SHEET_CHINH = "Khách cần xe"
SHEET_THONG_KE = "Thống kê"
SHEET_XEM_LAI = "Cần xem lại"
# Bài không có từ khoá nhưng có SĐT + tuyến: để người dùng lướt và bổ sung từ khoá
COT_XEM_LAI = [
    ("STT", 6), ("Thời gian đăng", 16), ("Thời gian quét", 16), ("SĐT", 14), ("Tên khách", 20),
    ("Tỉnh đi", 14), ("Tỉnh đến", 14), ("Loại xe", 16), ("Nội dung gốc", 70), ("Nhóm", 24), ("Link bài", 10),
]
TEN_COT_XEM_LAI = [c for c, _ in COT_XEM_LAI]
GIU_TOI_DA_XEM_LAI = 3000
COT = [
    ("STT", 6), ("Thời gian đăng", 16), ("Thời gian quét", 16), ("Trạng thái", 13), ("SĐT", 14),
    ("Tên khách", 20), ("Tỉnh đi", 14), ("Nơi đi chi tiết", 24), ("Tỉnh đến", 14), ("Nơi đến chi tiết", 24),
    ("Loại xe", 16), ("Thời gian cần", 13), ("Khách cũ?", 11), ("Nội dung gốc", 60),
    ("Nhóm", 24), ("Link bài", 10), ("Ghi chú", 24),
]
TEN_COT = [c for c, _ in COT]
# Bố cục trước (chưa có cột Thời gian đăng) — tự chuyển sang bố cục mới
TEN_COT_CU = [c for c in TEN_COT if c != "Thời gian đăng"]
VI_TRI = {ten: i for i, ten in enumerate(TEN_COT, start=1)}
CHU_COT = {ten: get_column_letter(i) for ten, i in VI_TRI.items()}
COT_CUOI = get_column_letter(len(TEN_COT))

TRANG_THAI = ["Mới", "Đã gọi", "Đã chốt", "Không nghe", "Bỏ qua"]
MAU_TRANG_THAI = {"Đã gọi": "FFF2CC", "Đã chốt": "C6EFCE", "Không nghe": "FCE4D6", "Bỏ qua": "D9D9D9"}
SO_DONG_DINH_DANG = 20000
DINH_DANG_GIO = "dd/mm/yyyy hh:mm"
GIU_BAI_DA_QUET_NGAY = 30
GIU_SAO_LUU = 14


# ---------------- Chống trùng ----------------

def doc_da_quet():
    try:
        with open(DA_QUET_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    han = time.time() - GIU_BAI_DA_QUET_NGAY * 86400
    return {k: v for k, v in data.items() if v >= han}


def ghi_da_quet(data):
    tam = DA_QUET_FILE + ".tmp"
    with open(tam, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tam, DA_QUET_FILE)


# ---------------- Chuyển đổi dữ liệu ----------------

def _ra_gio(v):
    """Chuỗi 'dd/mm/YYYY HH:MM' hoặc datetime -> datetime (không đọc được -> None)."""
    if isinstance(v, datetime):
        return v
    try:
        return datetime.strptime(str(v or "").strip()[:16], "%d/%m/%Y %H:%M")
    except ValueError:
        return None


def _link_tu_o(v):
    m = re.search(r'HYPERLINK\("([^"]+)"', str(v or ""))
    return m.group(1) if m else (str(v) if str(v or "").startswith("http") else "")


def _bai_sang_dong(b):
    return {
        "Thời gian đăng": _ra_gio(b.get("thoi_gian_dang")),
        "Thời gian quét": _ra_gio(b.get("thoi_diem")),
        "Trạng thái": "Mới",
        "SĐT": b.get("sdt", ""),
        "Tên khách": b.get("nguoi_dang", ""),
        "Tỉnh đi": b.get("tinh_di", ""),
        "Nơi đi chi tiết": b.get("noi_di", ""),
        "Tỉnh đến": b.get("tinh_den", ""),
        "Nơi đến chi tiết": b.get("noi_den", ""),
        "Loại xe": b.get("loai_xe", ""),
        "Thời gian cần": b.get("thoi_gian", ""),
        "Khách cũ?": b.get("khach_cu", ""),
        "Nội dung gốc": b.get("noi_dung", ""),
        "Nhóm": b.get("nhom", ""),
        "Link bài": b.get("link", ""),
        "Ghi chú": "",
    }


def dong_sang_bai(d):
    """Ngược lại của _bai_sang_dong: 1 dòng Excel -> bài (để đưa khách cũ vào hàng chờ file)."""
    def chu_gio(v):
        g = _ra_gio(v)
        return g.strftime("%d/%m/%Y %H:%M") if g else ""
    return {
        "thoi_gian_dang": chu_gio(d.get("Thời gian đăng")),
        "thoi_diem": chu_gio(d.get("Thời gian quét")),
        "sdt": str(d.get("SĐT") or ""),
        "nguoi_dang": str(d.get("Tên khách") or ""),
        "tinh_di": str(d.get("Tỉnh đi") or ""),
        "noi_di": str(d.get("Nơi đi chi tiết") or ""),
        "tinh_den": str(d.get("Tỉnh đến") or ""),
        "noi_den": str(d.get("Nơi đến chi tiết") or ""),
        "loai_xe": str(d.get("Loại xe") or ""),
        "thoi_gian": str(d.get("Thời gian cần") or ""),
        "khach_cu": str(d.get("Khách cũ?") or ""),
        "noi_dung": str(d.get("Nội dung gốc") or ""),
        "nhom": str(d.get("Nhóm") or ""),
        "link": str(d.get("Link bài") or ""),
    }


def khoa_dong(d):
    """Nhận diện 1 khách (dòng Excel): theo link bài, không có link thì theo SĐT + giờ + nội dung."""
    import hashlib
    link = str(d.get("Link bài") or "")
    if any(k in link for k in ("/posts/", "/permalink", "story_fbid=")):   # link nhóm thì mọi bài giống nhau
        return link
    gio = d.get("Thời gian đăng") or d.get("Thời gian quét")
    goc = f"{d.get('SĐT') or ''}|{gio}|{str(d.get('Nội dung gốc') or '')[:200]}"
    return "nd:" + hashlib.sha1(goc.encode()).hexdigest()


def _doc_dong_cu(ws, tieu_de):
    """Đọc các dòng dữ liệu đang có thành dict theo tên cột."""
    dong = []
    for r in ws.iter_rows(min_row=2, max_col=len(tieu_de), values_only=True):
        if not r or all(v in (None, "") for v in r):
            continue
        d = dict(zip(tieu_de, r))
        d["Link bài"] = _link_tu_o(d.get("Link bài"))
        d["Thời gian quét"] = _ra_gio(d.get("Thời gian quét"))
        d["Thời gian đăng"] = _ra_gio(d.get("Thời gian đăng"))
        # Dòng lưu từ trước khi tool biết tên huyện / thành phố: điền tỉnh còn trống
        for tinh, noi in (("Tỉnh đi", "Nơi đi chi tiết"), ("Tỉnh đến", "Nơi đến chi tiết")):
            if not d.get(tinh) and d.get(noi):
                d[tinh] = loc_bai.tim_tinh(str(d[noi])) or d.get(tinh)
        dong.append(d)
    return dong


def _tach_lai(d):
    """Dòng chuyển từ bố cục cũ: tách lại tuyến / loại xe bằng bộ tách mới nhất."""
    pt = loc_bai.phan_tich(d.get("Nội dung gốc") or "")
    d.update({"Tỉnh đi": pt["tinh_di"], "Nơi đi chi tiết": pt["noi_di"], "Tỉnh đến": pt["tinh_den"],
              "Nơi đến chi tiết": pt["noi_den"], "Loại xe": pt["loai_xe"]})
    return d


def _khoa_sap_xep(d):
    return d.get("Thời gian đăng") or d.get("Thời gian quét") or datetime.min


# ---------------- Ghi Excel ----------------

def _tao_sheet_chinh(wb):
    ws = wb.active
    ws.title = SHEET_CHINH
    ws.append(TEN_COT)
    for i, (_, rong) in enumerate(COT, start=1):
        o = ws.cell(row=1, column=i)
        o.font = Font(bold=True, color="FFFFFF")
        o.fill = PatternFill("solid", fgColor="1F6FEB")
        o.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.column_dimensions[o.column_letter].width = rong
    ws.freeze_panes = "A2"
    vung = f"A2:{COT_CUOI}{SO_DONG_DINH_DANG}"
    c_tt, c_sdt = CHU_COT["Trạng thái"], CHU_COT["SĐT"]

    dv = DataValidation(type="list", formula1='"' + ",".join(TRANG_THAI) + '"', allow_blank=True)
    dv.add(f"{c_tt}2:{c_tt}{SO_DONG_DINH_DANG}")
    ws.add_data_validation(dv)

    for tt, mau in MAU_TRANG_THAI.items():
        ws.conditional_formatting.add(
            vung, FormulaRule(formula=[f'${c_tt}2="{tt}"'], fill=PatternFill("solid", bgColor=mau), stopIfTrue=True))
    ws.conditional_formatting.add(
        vung, FormulaRule(formula=[f'AND($A2<>"",${c_sdt}2="")'], fill=PatternFill("solid", bgColor="EDEDED"),
                          font=Font(color="7F7F7F")))
    # Bài đăng lại: chữ xám nghiêng để dễ lướt qua
    c_cu = CHU_COT["Khách cũ?"]
    ws.conditional_formatting.add(
        vung, FormulaRule(formula=[f'LEFT(${c_cu}2,8)="Đăng lại"'], font=Font(color="8C8C8C", italic=True)))
    return ws


def _ghi_cac_dong(ws, cac_dong):
    for r, d in enumerate(cac_dong, start=2):
        for ten in TEN_COT:
            c = VI_TRI[ten]
            if ten == "STT":
                v = r - 1
            elif ten == "Link bài":
                v = None
            else:
                v = d.get(ten)
            o = ws.cell(row=r, column=c, value=v if v != "" else None)
            o.alignment = Alignment(vertical="top", wrap_text=(ten == "Nội dung gốc"))
            if ten in ("Thời gian đăng", "Thời gian quét") and isinstance(v, datetime):
                o.number_format = DINH_DANG_GIO
        if d.get("Link bài"):
            link = d["Link bài"].replace('"', "%22")
            o = ws.cell(row=r, column=VI_TRI["Link bài"], value=f'=HYPERLINK("{link}","Mở bài")')
            o.font = Font(color="0563C1", underline="single")
            o.alignment = Alignment(vertical="top")
        ws.cell(row=r, column=VI_TRI["SĐT"]).font = Font(bold=True)
    ws.auto_filter.ref = f"A1:{COT_CUOI}{max(1, len(cac_dong) + 1)}"


def _cac_sdt(o):
    return [s.strip() for s in str(o or "").split(",") if s.strip()]


def _dung_thong_ke(wb, cac_dong):
    if SHEET_THONG_KE in wb.sheetnames:
        del wb[SHEET_THONG_KE]
    ws = wb.create_sheet(SHEET_THONG_KE)

    theo_ngay = Counter(_khoa_sap_xep(d).date() for d in cac_dong if _khoa_sap_xep(d) != datetime.min)
    tuyen = Counter(f"{d.get('Tỉnh đi') or '?'} → {d.get('Tỉnh đến') or '?'}"
                    for d in cac_dong if d.get("Tỉnh đi") or d.get("Tỉnh đến"))
    tinh_di = Counter(d["Tỉnh đi"] for d in cac_dong if d.get("Tỉnh đi"))
    trang_thai = Counter(d.get("Trạng thái") or "(trống)" for d in cac_dong)

    bang = [
        (1, "Theo ngày đăng (30 ngày gần nhất)", ("Ngày", "Số khách"),
         [(n.strftime("%d/%m/%Y"), v) for n, v in sorted(theo_ngay.items(), reverse=True)[:30]]),
        (4, "Tuyến nhiều khách nhất", ("Tuyến", "Số khách"), tuyen.most_common(20)),
        (7, "Tỉnh đi nhiều nhất", ("Tỉnh", "Số khách"), tinh_di.most_common(20)),
        (10, "Trạng thái", ("Trạng thái", "Số dòng"), trang_thai.most_common()),
    ]
    for c0, tieu_de, dau, dong in bang:
        ws.cell(row=1, column=c0, value=tieu_de).font = Font(bold=True, size=12)
        for i, t in enumerate(dau):
            o = ws.cell(row=2, column=c0 + i, value=t)
            o.font = Font(bold=True, color="FFFFFF")
            o.fill = PatternFill("solid", fgColor="1F6FEB")
        for r, (k, v) in enumerate(dong, start=3):
            ws.cell(row=r, column=c0, value=k)
            ws.cell(row=r, column=c0 + 1, value=v)
        ws.column_dimensions[get_column_letter(c0)].width = 26 if c0 == 4 else 16
        ws.column_dimensions[get_column_letter(c0 + 1)].width = 10
    ws.cell(row=1, column=13, value=f"Tổng: {len(cac_dong)} khách — cập nhật {datetime.now():%H:%M %d/%m/%Y}").font = Font(italic=True)


def _ghi_sheet_xem_lai(wb, cac_dong):
    ws = wb.create_sheet(SHEET_XEM_LAI)
    ws.append(TEN_COT_XEM_LAI)
    for i, (_, rong) in enumerate(COT_XEM_LAI, start=1):
        o = ws.cell(row=1, column=i)
        o.font = Font(bold=True, color="FFFFFF")
        o.fill = PatternFill("solid", fgColor="8E5BB5")
        o.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.column_dimensions[o.column_letter].width = rong
    ws.freeze_panes = "A2"
    for r, d in enumerate(cac_dong, start=2):
        for c, ten in enumerate(TEN_COT_XEM_LAI, start=1):
            v = r - 1 if ten == "STT" else (None if ten == "Link bài" else d.get(ten))
            o = ws.cell(row=r, column=c, value=v if v != "" else None)
            o.alignment = Alignment(vertical="top", wrap_text=(ten == "Nội dung gốc"))
            if isinstance(v, datetime):
                o.number_format = DINH_DANG_GIO
        if d.get("Link bài"):
            link = d["Link bài"].replace('"', "%22")
            o = ws.cell(row=r, column=len(TEN_COT_XEM_LAI), value=f'=HYPERLINK("{link}","Mở bài")')
            o.font = Font(color="0563C1", underline="single")
    ws.auto_filter.ref = f"A1:{get_column_letter(len(TEN_COT_XEM_LAI))}{max(1, len(cac_dong) + 1)}"


def _tao_file(duong_dan, cac_dong, dong_xem_lai=None):
    wb = Workbook()
    ws = _tao_sheet_chinh(wb)
    _ghi_cac_dong(ws, cac_dong)
    _dung_thong_ke(wb, cac_dong)
    if dong_xem_lai:
        _ghi_sheet_xem_lai(wb, dong_xem_lai)
    # Ghi ra file tạm rồi mới thay file thật: tool có bị tắt / mất điện giữa lúc ghi
    # thì file cũ vẫn nguyên vẹn, không bị hỏng.
    goc, duoi = os.path.splitext(duong_dan)
    tam = f"{goc}.dang_ghi{duoi}"
    wb.save(tam)
    try:
        os.replace(tam, duong_dan)
        return duong_dan
    except PermissionError:
        # File đang mở trong Excel (Windows khoá file): giữ bản mới ở file phụ, không mất kết quả
        phu = f"{goc}_{datetime.now():%Y%m%d_%H%M%S}{duoi}"
        os.replace(tam, phu)
        return phu


def sao_luu_hang_ngay(duong_dan):
    """Lần ghi đầu tiên mỗi ngày: chép file Excel vào thư mục sao_luu cạnh nó, giữ GIU_SAO_LUU bản mới nhất.

    Lỗi sao lưu không được làm hỏng việc lưu khách nên chỉ bỏ qua.
    """
    try:
        if not os.path.exists(duong_dan):
            return
        thu_muc = os.path.join(os.path.dirname(os.path.abspath(duong_dan)), "sao_luu")
        ten, duoi = os.path.splitext(os.path.basename(duong_dan))
        dich = os.path.join(thu_muc, f"{ten}_{datetime.now():%Y%m%d}{duoi}")
        if os.path.exists(dich):
            return
        load_workbook(duong_dan, read_only=True).close()   # file hỏng thì không chép đè lên dãy bản tốt
        os.makedirs(thu_muc, exist_ok=True)
        shutil.copy2(duong_dan, dich + ".tmp")
        os.replace(dich + ".tmp", dich)
        mau = re.compile(re.escape(ten) + r"_\d{8}" + re.escape(duoi))
        for cu in sorted(f for f in os.listdir(thu_muc) if mau.fullmatch(f))[:-GIU_SAO_LUU]:
            os.remove(os.path.join(thu_muc, cu))
    except Exception:
        pass


def them_vao_excel(duong_dan, cac_bai, xem_lai=()):
    """Thêm bài mới vào file tổng, sắp lại theo thời gian đăng (mới nhất trên cùng).

    `xem_lai`: bài không có từ khoá nhưng có SĐT + tuyến -> sheet "Cần xem lại".
    Gắn thêm b['khach_cu'] cho từng bài. Trả về đường dẫn thực sự đã ghi.
    """
    if not cac_bai and not xem_lai:
        return duong_dan
    os.makedirs(os.path.dirname(os.path.abspath(duong_dan)), exist_ok=True)

    sao_luu_hang_ngay(duong_dan)
    dong_cu, xem_lai_cu = [], []
    wb = None
    if os.path.exists(duong_dan):
        try:
            wb = load_workbook(duong_dan)
        except Exception:
            # File hỏng (vd: bản cũ bị ghi dở): cất sang bên để còn cứu, tạo file mới để không dừng ghi
            goc, duoi = os.path.splitext(duong_dan)
            os.replace(duong_dan, f"{goc}_hong_{datetime.now():%Y%m%d_%H%M%S}{duoi}")
    if wb is not None:
        if SHEET_XEM_LAI in wb.sheetnames:
            ws_xl = wb[SHEET_XEM_LAI]
            if [c.value for c in ws_xl[1]][:len(TEN_COT_XEM_LAI)] == TEN_COT_XEM_LAI:
                xem_lai_cu = _doc_dong_cu(ws_xl, TEN_COT_XEM_LAI)
        ws = wb[SHEET_CHINH] if SHEET_CHINH in wb.sheetnames else wb.active
        tieu_de = [c.value for c in ws[1]]
        if tieu_de[:len(TEN_COT)] == TEN_COT:
            dong_cu = _doc_dong_cu(ws, TEN_COT)
        elif tieu_de[:len(TEN_COT_CU)] == TEN_COT_CU:
            dong_cu = [_tach_lai(d) for d in _doc_dong_cu(ws, TEN_COT_CU)]
        else:
            # Không nhận ra bố cục: cất file cũ sang bên, không ghi đè
            goc, duoi = os.path.splitext(duong_dan)
            os.replace(duong_dan, f"{goc}_bo_cuc_cu_{datetime.now():%Y%m%d_%H%M}{duoi}")

    dem_sdt = Counter(s for d in dong_cu for s in _cac_sdt(d.get("SĐT")))
    # Đếm "khách cũ" theo thứ tự đăng: bài đăng trước tính trước
    for b in sorted(cac_bai, key=lambda b: _ra_gio(b.get("thoi_gian_dang")) or _ra_gio(b.get("thoi_diem")) or datetime.min):
        lan = max((dem_sdt[s] for s in _cac_sdt(b.get("sdt"))), default=0) + 1
        b["khach_cu"] = f"Lần thứ {lan}" if lan > 1 else "Mới"
        if b.get("dang_lai"):
            # Bài đăng lại: vẫn lưu để đủ dữ liệu, nhưng ghi rõ là không nhắn Telegram lần nữa
            b["khach_cu"] = f"Đăng lại (đã báo {b['dang_lai']})"
        for s in _cac_sdt(b.get("sdt")):
            dem_sdt[s] += 1

    tat_ca = [_bai_sang_dong(b) for b in cac_bai] + dong_cu
    tat_ca.sort(key=_khoa_sap_xep, reverse=True)
    tat_ca_xl = [_bai_sang_dong(b) for b in xem_lai] + xem_lai_cu
    tat_ca_xl.sort(key=_khoa_sap_xep, reverse=True)
    return _tao_file(duong_dan, tat_ca, tat_ca_xl[:GIU_TOI_DA_XEM_LAI])


def tao_file_dot(duong_dan, cac_bai):
    """File riêng chỉ chứa các bài của 1 đợt (để gửi Telegram), bài mới đăng trên cùng."""
    cac_dong = sorted((_bai_sang_dong(b) for b in cac_bai), key=_khoa_sap_xep, reverse=True)
    return _tao_file(duong_dan, cac_dong)


# ---------------- Đọc lại để trả lời lệnh Telegram ----------------

def la_dang_lai(d):
    return str(d.get("Khách cũ?") or "").startswith("Đăng lại")


def doc_tat_ca(duong_dan):
    """Toàn bộ dòng của sheet chính (dict theo tên cột), mới nhất trên cùng. Lỗi -> []."""
    if not os.path.exists(duong_dan):
        return []
    for _ in range(3):   # file có thể đang được ghi dở: thử lại vài lần
        try:
            wb = load_workbook(duong_dan, read_only=True)
            ws = wb[SHEET_CHINH]
            tieu_de = [c.value for c in next(ws.iter_rows(max_row=1))]
            if tieu_de[:len(TEN_COT)] == TEN_COT:
                dong = _doc_dong_cu(ws, TEN_COT)
            elif tieu_de[:len(TEN_COT_CU)] == TEN_COT_CU:
                dong = [_tach_lai(d) for d in _doc_dong_cu(ws, TEN_COT_CU)]
            else:
                return []
            wb.close()
            return sorted(dong, key=_khoa_sap_xep, reverse=True)
        except Exception:
            time.sleep(1.5)
    return []


def tao_file_tu_dong(duong_dan, cac_dong):
    """Tạo file Excel (cùng bố cục) từ các dòng đã đọc bằng doc_tat_ca()."""
    return _tao_file(duong_dan, sorted(cac_dong, key=_khoa_sap_xep, reverse=True))
