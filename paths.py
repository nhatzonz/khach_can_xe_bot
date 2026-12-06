"""
Thư mục làm việc của tool, chạy đúng cả khi chạy mã nguồn lẫn khi đóng gói
bằng PyInstaller (xem giải thích chi tiết ở tool_auto/paths.py).

  BUNDLE_DIR : tài nguyên đóng kèm, chỉ đọc
  DATA_DIR   : dữ liệu người dùng (config, profile Chrome, Excel), giữ lâu dài
"""
import os
import sys

TEN_UNG_DUNG = "ToolQuetNhomCanXe"

if getattr(sys, "frozen", False):
    BUNDLE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    _thu_muc_exe = os.path.dirname(os.path.abspath(sys.executable))
    if sys.platform == "darwin" and ".app/Contents/MacOS" in _thu_muc_exe:
        DATA_DIR = os.path.join(os.path.expanduser("~/Library/Application Support"), TEN_UNG_DUNG)
    else:
        DATA_DIR = _thu_muc_exe
else:
    BUNDLE_DIR = DATA_DIR = os.path.dirname(os.path.abspath(__file__))

os.makedirs(DATA_DIR, exist_ok=True)


def data_path(*parts):
    return os.path.join(DATA_DIR, *parts)


PROFILES_DIR = data_path("fb_profiles")
CONFIG_FILE = data_path("config.json")
DA_QUET_FILE = data_path("da_quet.json")
TRANG_THAI_NHOM_FILE = data_path("trang_thai_nhom.json")   # lần quét thành công cuối của từng nhóm
EXCEL_MAC_DINH = data_path("ket_qua_can_xe.xlsx")
