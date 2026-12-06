"""
Tự mở tool khi bật máy / đăng nhập, và chặn chạy 2 bản tool cùng lúc.

macOS  : tạo file ~/Library/LaunchAgents/<tên>.plist. macOS tự chạy tool mỗi lần
         đăng nhập; nếu tool bị văng (thoát do lỗi) thì tự mở lại. Bạn đóng tool
         bình thường thì KHÔNG bị mở lại.
Windows: thêm 1 dòng vào HKCU\\...\\Run (mục khởi động của tài khoản Windows).

Lưu ý: máy phải tự ĐĂNG NHẬP sau khi khởi động thì tool mới chạy được
(macOS có bật mật khẩu FileVault thì phải gõ mật khẩu sau mỗi lần khởi động).
"""
import os
import plistlib
import subprocess
import sys

from paths import DATA_DIR, data_path

NHAN = "com.toolquetnhom.canxe"
CO_TU_DONG = "--tu-dong"   # mở bởi hệ điều hành lúc khởi động


def _lenh_chay():
    if getattr(sys, "frozen", False):
        return [sys.executable, CO_TU_DONG]
    return [sys.executable, os.path.abspath(os.path.join(os.path.dirname(__file__), "gui.py")), CO_TU_DONG]


def _plist_path():
    return os.path.expanduser(f"~/Library/LaunchAgents/{NHAN}.plist")


def dang_bat():
    if sys.platform == "darwin":
        return os.path.exists(_plist_path())
    if sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
                winreg.QueryValueEx(k, NHAN)
                return True
        except OSError:
            return False
    return False


def bat():
    """Bật tự khởi động. Trả về (thành_công, thông_báo)."""
    try:
        if sys.platform == "darwin":
            os.makedirs(os.path.dirname(_plist_path()), exist_ok=True)
            noi_dung = {
                "Label": NHAN,
                "ProgramArguments": _lenh_chay(),
                "WorkingDirectory": DATA_DIR,
                "RunAtLoad": True,
                # Văng do lỗi thì mở lại; người dùng tự đóng (thoát bình thường) thì thôi
                "KeepAlive": {"SuccessfulExit": False},
                "ThrottleInterval": 60,
                "StandardErrorPath": data_path("tool_loi.log"),
                "LimitLoadToSessionType": "Aqua",
            }
            with open(_plist_path(), "wb") as f:
                plistlib.dump(noi_dung, f)
            return True, "Đã bật: tool sẽ tự mở mỗi khi đăng nhập máy."
        if sys.platform == "win32":
            import winreg
            lenh = subprocess.list2cmdline(_lenh_chay())
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run",
                                0, winreg.KEY_SET_VALUE) as k:
                winreg.SetValueEx(k, NHAN, 0, winreg.REG_SZ, lenh)
            return True, "Đã bật: tool sẽ tự mở mỗi khi đăng nhập Windows."
        return False, "Hệ điều hành này chưa hỗ trợ tự khởi động."
    except Exception as e:
        return False, f"Không bật được tự khởi động: {e}"


def tat():
    try:
        if sys.platform == "darwin":
            if os.path.exists(_plist_path()):
                os.remove(_plist_path())
        elif sys.platform == "win32":
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run",
                                0, winreg.KEY_SET_VALUE) as k:
                try:
                    winreg.DeleteValue(k, NHAN)
                except OSError:
                    pass
        return True, "Đã tắt tự khởi động."
    except Exception as e:
        return False, f"Không tắt được tự khởi động: {e}"


# ---------------- Chỉ cho chạy 1 bản tool ----------------
_file_khoa = None


def giu_khoa_mot_ban():
    """True nếu giành được quyền chạy; False nếu đã có 1 bản tool khác đang mở.

    2 bản cùng chạy sẽ tranh nhau profile Chrome, ghi đè Excel/cài đặt của nhau
    và cùng đọc lệnh Telegram — nên chặn ngay từ đầu.
    """
    global _file_khoa
    _file_khoa = open(data_path("tool.lock"), "a+")
    try:
        if sys.platform == "win32":
            import msvcrt
            _file_khoa.seek(0)
            msvcrt.locking(_file_khoa.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(_file_khoa.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False
