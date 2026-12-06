"""
Các cơ chế giảm nguy cơ bị Facebook checkpoint / khoá nick khi quét:

  1. Nghỉ ngẫu nhiên giữa các nhóm, giữa các lần cuộn; cuộn xa gần ngẫu nhiên.
  2. Chu kỳ quét tự động lệch ngẫu nhiên ±20% (30 phút -> 24..36 phút).
  3. Giờ nghỉ đêm: không quét trong khung giờ cài đặt (mặc định 23h - 6h).
  4. Thỉnh thoảng nghỉ dài hơn bình thường, như người thật bỏ điện thoại xuống.

Mục tiêu là để nhịp truy cập không đều như máy — kiểu "cứ đúng 15 phút vào
đúng 10 nhóm, mỗi nhóm cuộn đúng 8 lần" là dấu hiệu tự động hoá rõ nhất.
"""
import random
from datetime import datetime, timedelta

LECH_CHU_KY = 0.20          # ±20%
XAC_SUAT_NGHI_DAI_LUOT = 0.15   # 15% số lượt được nghỉ thêm 10–25 phút
XAC_SUAT_NGHI_DAI_NHOM = 0.10   # 10% số nhóm được nghỉ thêm 30–90 giây


def nghi_giua_nhom(co_ban_giay):
    """Thời gian nghỉ giữa 2 nhóm: cơ bản + ngẫu nhiên, đôi khi nghỉ hẳn lâu hơn."""
    co_ban = max(3.0, float(co_ban_giay))
    giay = random.uniform(co_ban, co_ban * 1.8)
    if random.random() < XAC_SUAT_NGHI_DAI_NHOM:
        giay += random.uniform(30, 90)
    return giay


def nghi_sau_cuon():
    return random.uniform(2.0, 5.5)


def khoang_cuon():
    return random.randint(1400, 3200)


def so_lan_cuon(cai_dat):
    """Mỗi nhóm cuộn lệch ±2 lần quanh giá trị cài đặt (tối thiểu 1)."""
    n = int(cai_dat)
    return max(1, n + random.randint(-2, 2)) if n > 2 else max(1, n)


CHO_TOI_THIEU_PHUT = 10     # xong lượt luôn nghỉ ít nhất bấy nhiêu phút


def thoi_gian_cho_luot_sau(chu_ky_phut, giay_da_quet=0):
    """Số giây chờ tới lượt quét sau. Trả về (giây, có_nghỉ_dài).

    Chu kỳ tính từ lúc BẮT ĐẦU lượt: lượt quét mất bao lâu thì trừ bớt vào thời gian
    chờ, để thêm nhóm không làm nhịp quét chậm dần. Luôn nghỉ ít nhất 10 phút.
    """
    giay = chu_ky_phut * 60 * random.uniform(1 - LECH_CHU_KY, 1 + LECH_CHU_KY) - giay_da_quet
    giay = max(giay, CHO_TOI_THIEU_PHUT * 60 * random.uniform(1, 1.3))
    nghi_dai = random.random() < XAC_SUAT_NGHI_DAI_LUOT
    if nghi_dai:
        giay += random.uniform(10, 25) * 60
    return giay, nghi_dai


# ---- Quét theo độ "nóng" của nhóm ----
# Tốc độ = số bài mới mỗi giờ, tool tự đo mỗi lần đọc trọn 1 nhóm (đọc tới bài lần trước).
# Nhóm ít bài vào thưa hơn; lúc vào vẫn đọc bù tới bài lần trước nên không sót bài,
# chỉ báo chậm hơn một chút — đổi lại số lần vào Facebook mỗi ngày giảm hẳn.
NHOM_NONG = 6.0      # ≥ 6 bài/giờ (~150 bài/ngày): quét mọi lượt
NHOM_VUA = 2.0       # 2–6 bài/giờ (~50–150 bài/ngày): cách 1 lượt; dưới 2: cách 2 lượt
_NGUONG_CHU_KY = {1: 0, 2: 1.4, 3: 2.4}   # phải cách lần quét trước ít nhất bấy nhiêu chu kỳ


def hang_nhom(toc_do):
    """1 = mọi lượt, 2 = cách 1 lượt, 3 = cách 2 lượt. Chưa đo được -> 1."""
    if toc_do is None or toc_do >= NHOM_NONG:
        return 1
    return 2 if toc_do >= NHOM_VUA else 3


def mo_ta_hang(hang):
    return {1: "quét mọi lượt", 2: "cách 1 lượt", 3: "cách 2 lượt"}[hang]


def chon_nhom_den_luot(nhom, trang_thai, chu_ky_phut, bay_gio=None):
    """Tách danh sách nhóm thành (quét lượt này, để lượt sau)."""
    import time
    bay_gio = bay_gio or time.time()
    chon, de_sau = [], []
    for link in nhom:
        tt = trang_thai.get(link, {})
        cach = bay_gio - tt.get("lan_thanh_cong", 0)
        nguong = _NGUONG_CHU_KY[hang_nhom(tt.get("toc_do"))] * chu_ky_phut * 60
        (chon if cach >= nguong else de_sau).append(link)
    return chon, de_sau


def cap_nhat_toc_do(tt_cu, bat_dau, so_bai_moi, doc_toi_bai_cu):
    """Tính lại tốc độ (bài/giờ) sau 1 lần đọc trọn nhóm. Không đo được thì giữ số cũ."""
    cu = tt_cu.get("toc_do")
    truoc = tt_cu.get("lan_thanh_cong")
    if not (truoc and doc_toi_bai_cu):
        return cu   # lần đầu, hoặc dừng do giới hạn cuộn: số bài đếm được chưa đủ
    gio = (bat_dau - truoc) / 3600
    if not 0.2 <= gio <= 4:
        return cu   # quá gần, hoặc qua đêm (ban đêm ít bài, làm tốc độ thấp sai)
    moi = so_bai_moi / gio
    return round(moi if cu is None else 0.6 * cu + 0.4 * moi, 2)


def dang_gio_nghi(cfg, luc=None):
    if not cfg.get("nghi_dem_bat"):
        return False
    gio = (luc or datetime.now()).hour
    tu, den = int(cfg.get("nghi_dem_tu", 23)), int(cfg.get("nghi_dem_den", 6))
    if tu == den:
        return False
    if tu < den:
        return tu <= gio < den
    return gio >= tu or gio < den   # khung qua nửa đêm, vd 23h -> 6h


def luc_het_gio_nghi(cfg, luc=None):
    """Thời điểm kết thúc giờ nghỉ đêm (cộng thêm vài phút ngẫu nhiên để không vào đúng 6:00:00)."""
    luc = luc or datetime.now()
    den = int(cfg.get("nghi_dem_den", 6))
    het = luc.replace(hour=den, minute=0, second=0, microsecond=0)
    if het <= luc:
        het += timedelta(days=1)
    return het + timedelta(minutes=random.uniform(0, 20))
