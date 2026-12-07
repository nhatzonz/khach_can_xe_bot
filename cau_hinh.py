"""Đọc / ghi config.json. Thiếu khoá nào thì lấy giá trị mặc định."""
import copy
import json
import os

from paths import CONFIG_FILE, EXCEL_MAC_DINH

# Từ khoá viết có dấu hay không dấu đều được: so khớp sau khi đã bỏ dấu.
TU_KHOA_CAN_MAC_DINH = [
    "cần xe", "can xe", "cần 1 xe", "cần một xe", "cần gấp xe", "cần thuê xe",
    "tìm xe", "tim xe", "thuê xe", "cần tìm xe", "ai có xe", "nhà xe nào",
    "bác tài nào", "cần đầu kéo", "cần cont", "cần container", "cần xe tải",
    "cần xe cẩu", "cần xe ben", "cần chở", "cần chuyển hàng", "cần vận chuyển",
    "ghép hàng", "cần ghép",
]

# Bài của nhà xe / tài xế tự quảng cáo — không phải khách cần xe.
TU_KHOA_LOAI_MAC_DINH = [
    "nhận chở", "nhận vận chuyển", "nhận chuyển", "nhận ghép", "nhận bao xe",
    "xe trống", "xe rỗng", "xe rỗi", "xe chiều về", "chiều về trống",
    "cần hàng", "tìm hàng", "cần tìm hàng", "xin hàng", "xin chuyến",
    "cho thuê xe", "chuyên chở", "chuyên vận chuyển", "chuyên tuyến",
    "xe nhà em", "xe nhà mình", "bán xe", "tuyển lái", "tuyển tài xế",
    "đang gom hàng", "gom hàng", "khách cần gửi hàng", "nhận gửi hàng", "bao xe liên hệ",
    "cần mua xe", "mua xe", "mua thêm xe", "cần mua", "thu mua xe", "thanh lý xe", "cần bán xe",
    "xe tải ghép hàng", "đón trả tận nơi", "giao nhận tận nơi", "nhận hàng tận nơi", "tuyến 1",
    "chạy hằng ngày", "chạy hàng ngày",
    "đang trống xe", "trống xe", "ngày nào bên em", "bên em có xuất", "bên em nhận",
    "cần gửi ghép hàng", "ghép hàng gì", "còn chỗ ghép", "tìm nguồn hàng", "hỗ trợ lấy hàng",
    "mọi lúc mọi nơi", "mọi lúc - mọi nơi", "giao hàng tận nhà", "giao tận nhà", "trả tận chỗ", "vốn ban đầu", "trả góp", "quý khách", "ai cần xe", "các bác cần xe", "anh chị cần xe", "anh/chị cần xe", "a e cần xe", "mọi người cần chở hàng", "ai có hàng", "bác nào có hàng", "ace gửi ghép", "anh chị gửi ghép", "chào mừng các thành viên", "dịch vụ chở hàng", "nhận ký gửi", "và ngược lại", "vào tất cả các đường cấm",
]

MAC_DINH = {
    "tai_khoan": "",
    "nhom": [],                # tất cả nhóm (gộp từ nhom_theo_nick)
    "nhom_theo_nick": {},      # {tên nick: [link nhóm]}; trống = nick `tai_khoan` quét hết `nhom`
    "tu_khoa_can": TU_KHOA_CAN_MAC_DINH,
    "tu_khoa_loai": TU_KHOA_LOAI_MAC_DINH,
    "so_lan_cuon": 8,          # (bản cũ, không còn dùng — giờ cuộn tới khi gặp bài đã xem)
    "cuon_toi_da": 30,         # giới hạn trên số lần cuộn mỗi nhóm (khi đọc bù sau lúc tắt tool)
    "lui_toi_da_gio": 24,      # đọc bù lùi về tối đa bao nhiêu giờ
    "luu_bai_xem_lai": True,   # lưu bài không có từ khoá nhưng có SĐT + tuyến vào sheet "Cần xem lại"
    "chu_ky_phut": 30,         # quét tự động lặp lại sau bao nhiêu phút (thực tế lệch ±20%)
    "nghi_giua_nhom_giay": 8,  # nghỉ giữa 2 nhóm để tránh bị Facebook chặn
    "an_trinh_duyet": False,
    "nghi_dem_bat": True,      # không quét ban đêm
    "nghi_dem_tu": 23,
    "nghi_dem_den": 6,
    "file_excel": EXCEL_MAC_DINH,
    "telegram_bat": False,
    "telegram_token": "",
    "telegram_chat_id": "",
    "telegram_nguoi_ra_lenh": "",      # ID Telegram được dùng lệnh, cách nhau dấu phẩy; trống = mọi người trong chat
    "telegram_tin_tung_bai": True,     # gửi tin nhắn ngay khi thấy từng bài
    "telegram_gui_file": True,         # gửi file Excel các bài mới theo chu kỳ
    "telegram_chu_ky_file_phut": 30,
    "telegram_nhom_phu": [],           # nhóm Telegram phụ theo tuyến (xem nhom_phu.py)
    "tu_khoi_dong": False,             # tự mở tool khi bật máy / đăng nhập
    "tu_quet_khi_mo": False,           # mở tool là tự bắt đầu quét tự động
}


# Từ khoá thêm ở các bản sau. Người dùng đã lưu danh sách riêng trong
# config.json thì MAC_DINH không còn tác dụng, nên bổ sung vào danh sách đã lưu
# — mỗi đợt chỉ một lần, để từ nào người dùng tự xoá thì không bị thêm lại.
BO_SUNG = {
    "loai_gom_hang": ("tu_khoa_loai", ["đang gom hàng", "gom hàng", "khách cần gửi hàng",
                                       "nhận gửi hàng", "bao xe liên hệ"]),
    "loai_mua_ban_xe": ("tu_khoa_loai", ["cần mua xe", "mua xe", "mua thêm xe", "cần mua",
                                         "thu mua xe", "thanh lý xe", "cần bán xe"]),
    # Quảng cáo nhà xe ghép hàng (thấy trong lần quét thật 30/11)
    "loai_quang_cao_ghep": ("tu_khoa_loai", ["xe tải ghép hàng", "đón trả tận nơi", "giao nhận tận nơi", "nhận hàng tận nơi", "tuyến 1", "chạy hằng ngày", "chạy hàng ngày"]),
    # Nhà xe báo xe trống / mời gửi ghép (thấy khi chạy thử /tuyen ct 01/12)
    "loai_xe_trong_moi_ghep": ("tu_khoa_loai", ["đang trống xe", "trống xe", "ngày nào bên em", "bên em có xuất", "bên em nhận", "cần gửi ghép hàng", "ghép hàng gì", "còn chỗ ghép", "tìm nguồn hàng", "hỗ trợ lấy hàng"]),
    # Quảng cáo nhà xe / bán xe còn lọt (đối chiếu 2.362 khách trong Excel ngày 03/12)
    "loai_quang_cao_0312": ("tu_khoa_loai", ["mọi lúc mọi nơi", "mọi lúc - mọi nơi", "giao hàng tận nhà", "giao tận nhà", "trả tận chỗ", "vốn ban đầu", "trả góp", "quý khách", "ai cần xe", "các bác cần xe", "anh chị cần xe", "anh/chị cần xe", "a e cần xe", "mọi người cần chở hàng", "ai có hàng", "bác nào có hàng", "ace gửi ghép", "anh chị gửi ghép", "chào mừng các thành viên", "dịch vụ chở hàng", "nhận ký gửi", "và ngược lại", "vào tất cả các đường cấm"]),
}


def doc():
    cfg = copy.deepcopy(MAC_DINH)
    co_file = os.path.exists(CONFIG_FILE)
    if co_file:
        try:
            with open(CONFIG_FILE, encoding="utf-8") as f:
                cfg.update(json.load(f))
        except (OSError, ValueError):
            pass
    da_ap = cfg.setdefault("bo_sung_da_ap", [])
    for ma, (khoa, tu_moi) in BO_SUNG.items():
        if ma in da_ap:
            continue
        if co_file:
            cfg[khoa] = list(cfg[khoa]) + [t for t in tu_moi if t not in cfg[khoa]]
        da_ap.append(ma)
    return cfg


def ghi(cfg):
    tam = CONFIG_FILE + ".tmp"
    with open(tam, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tam, CONFIG_FILE)
