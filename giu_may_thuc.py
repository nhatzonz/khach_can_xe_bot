"""
Giữ máy không tự ngủ trong lúc quét tự động. Dừng quét là máy ngủ lại bình thường.

  - macOS : chạy lệnh `caffeinate` có sẵn của hệ thống. Gắn với tiến trình tool
            (-w) nên tool có tắt đột ngột thì caffeinate cũng tự thoát theo.
  - Windows: báo cho hệ điều hành qua SetThreadExecutionState.
Chỉ chặn ngủ do để máy không, màn hình vẫn được phép tắt cho đỡ tốn điện.
Lưu ý: GẬP MÀN HÌNH MacBook thì máy vẫn ngủ — đó là quy định của macOS.
"""
import os
import subprocess
import sys

_ES_CONTINUOUS = 0x80000000
_ES_SYSTEM_REQUIRED = 0x00000001


class GiuMayThuc:
    def __init__(self, log=None):
        self._log = log or (lambda _: None)
        self._tien_trinh = None
        self._windows = False

    def __enter__(self):
        try:
            if sys.platform == "darwin":
                # -i: không ngủ khi để không; -s: không ngủ khi đang cắm sạc
                self._tien_trinh = subprocess.Popen(
                    ["caffeinate", "-i", "-s", "-w", str(os.getpid())],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            elif sys.platform == "win32":
                import ctypes
                ctypes.windll.kernel32.SetThreadExecutionState(_ES_CONTINUOUS | _ES_SYSTEM_REQUIRED)
                self._windows = True
            else:
                return self
            self._log("☕ Đã bật giữ máy không ngủ trong lúc quét tự động.")
        except Exception as e:
            self._log(f"⚠ Không bật được chống ngủ máy: {e}")
        return self

    def __exit__(self, *_):
        try:
            if self._tien_trinh and self._tien_trinh.poll() is None:
                self._tien_trinh.terminate()
                self._tien_trinh.wait(timeout=5)
            if self._windows:
                import ctypes
                ctypes.windll.kernel32.SetThreadExecutionState(_ES_CONTINUOUS)
            if self._tien_trinh or self._windows:
                self._log("Đã tắt chống ngủ máy.")
        except Exception:
            pass
        self._tien_trinh, self._windows = None, False
        return False
