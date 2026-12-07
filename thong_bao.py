"""Gửi thông báo qua bot Telegram (chỉ dùng thư viện chuẩn, không cần cài thêm)."""
import html
import json
import os
import queue
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid


def lam_sach(gia_tri):
    """Bỏ mọi dấu cách / xuống dòng: token và chat_id không bao giờ chứa chúng,
    nhưng copy từ Telegram hay bị dính (token dài nên bị ngắt dòng)."""
    return "".join(str(gia_tri or "").split())


# ---------------- Nhịp gửi (tránh bị Telegram chặn) ----------------
# Telegram giới hạn: nhóm ~20 tin/phút, chat riêng ~1 tin/giây. Gửi nhanh hơn sẽ bị
# trả lỗi 429 "Too Many Requests: retry after N" và tin đó mất. Mọi lần gửi đi qua
# đây: xếp hàng, giữ khoảng cách, bị 429 thì chờ đúng N giây rồi gửi lại.
# Mỗi chat 1 khoá riêng: nhóm chính và các nhóm phụ gửi song song, không chờ nhau.
_khoa_tao = threading.Lock()
_khoa_chat = {}
_lan_gui_cuoi = {}
SO_LAN_THU = 4


def _khoa_cua(chat_id):
    with _khoa_tao:
        return _khoa_chat.setdefault(chat_id, threading.Lock())


def _khoang_cach(chat_id):
    return 3.2 if str(chat_id).startswith("-") else 1.1   # số âm = nhóm


def _gui_co_nhip(chat_id, gui_mot_lan):
    """`gui_mot_lan()` trả (ok, lỗi, chờ_giây_nếu_429)."""
    chat_id = lam_sach(chat_id)
    loi = ""
    with _khoa_cua(chat_id):
        for _ in range(SO_LAN_THU):
            con = _lan_gui_cuoi.get(chat_id, 0) + _khoang_cach(chat_id) - time.time()
            if con > 0:
                time.sleep(con)
            ok, loi, cho = gui_mot_lan()
            _lan_gui_cuoi[chat_id] = time.time()
            if ok or not cho:
                return ok, loi   # cho > 0: bị 429 hoặc rớt mạng, chờ rồi gửi lại
            time.sleep(min(cho, 120) + 1)   # 429: chờ đúng thời gian Telegram yêu cầu
    return False, loi


def _doc_loi_http(e):
    try:
        d = json.loads(e.read().decode())
    except Exception:
        return str(e), 0
    cho = (d.get("parameters") or {}).get("retry_after", 0) if e.code == 429 else 0
    return f"Telegram từ chối: {d.get('description', '')}", cho


def _cho_neu_rot_mang(e):
    """Chưa kết nối / chưa gửi được (URLError): thử lại sau 5 giây. Lỗi khác (hết giờ chờ trả lời)
    có thể Telegram đã nhận rồi nên không gửi lại, tránh trùng tin."""
    return 5 if isinstance(e, urllib.error.URLError) else 0


def co_link_bai(link):
    """True nếu link trỏ thẳng tới bài viết (không phải chỉ link nhóm)."""
    return any(k in (link or "") for k in ("/posts/", "/permalink", "story_fbid="))


def gui_telegram(token, chat_id, noi_dung_html):
    """Gửi 1 tin nhắn (chờ đúng nhịp, tự gửi lại khi bị 429). Trả về (thành_công, thông_báo_lỗi)."""
    if not token or not chat_id:
        return False, "Chưa nhập Bot token hoặc Chat ID."
    url = f"https://api.telegram.org/bot{lam_sach(token)}/sendMessage"
    data = urllib.parse.urlencode({
        "chat_id": lam_sach(chat_id),
        "text": noi_dung_html[:4000],
        "parse_mode": "HTML",
        "disable_web_page_preview": "true",
    }).encode()

    def mot_lan():
        try:
            with urllib.request.urlopen(url, data=data, timeout=20) as r:
                kq = json.loads(r.read().decode())
            return bool(kq.get("ok")), kq.get("description", ""), 0
        except urllib.error.HTTPError as e:
            loi, cho = _doc_loi_http(e)
            return False, loi, cho
        except Exception as e:
            return False, f"Không kết nối được Telegram: {e}", _cho_neu_rot_mang(e)

    return _gui_co_nhip(chat_id, mot_lan)


# ---------------- Hàng chờ tin nhắn (gửi nền, không bắt việc quét phải đợi) ----------------
# Mỗi chat 1 hàng + 1 luồng gửi riêng: tin nhóm phụ không làm tin nhóm chính phải xếp sau.
_khoa_hang = threading.Lock()
_hang_tin = {}     # {chat_id: queue.Queue}
_luong_tin = {}    # {chat_id: Thread}


def xep_hang_tin(token, chat_id, noi_dung_html, log=None):
    """Đưa 1 tin vào hàng chờ của chat đó; luồng nền gửi lần lượt đúng nhịp. Không chặn người gọi."""
    chat_id = lam_sach(chat_id)
    with _khoa_hang:
        hang = _hang_tin.setdefault(chat_id, queue.Queue())
        hang.put((token, chat_id, noi_dung_html, log))
        luong = _luong_tin.get(chat_id)
        if luong is None or not luong.is_alive():
            luong = threading.Thread(target=_chay_hang_tin, args=(hang,), daemon=True)
            _luong_tin[chat_id] = luong
            luong.start()


def so_tin_dang_cho(chat_id=None):
    if chat_id is not None:
        hang = _hang_tin.get(lam_sach(chat_id))
        return hang.qsize() if hang else 0
    return sum(h.qsize() for h in list(_hang_tin.values()))


def _chay_hang_tin(hang):
    while True:
        token, chat_id, nd, log = hang.get()
        try:
            ok, loi = gui_telegram(token, chat_id, nd)
            if not ok and log:
                log(f"  ⚠ Gửi tin Telegram lỗi: {loi}")
        except Exception as e:
            if log:
                log(f"  ⚠ Gửi tin Telegram lỗi: {e}")


def gui_file_telegram(token, chat_id, duong_dan, chu_thich_html=""):
    """Gửi 1 file (Excel) kèm chú thích. Trả về (thành_công, thông_báo_lỗi)."""
    if not token or not chat_id:
        return False, "Chưa nhập Bot token hoặc Chat ID."
    ranh_gioi = "----ToolQuetNhom" + uuid.uuid4().hex
    ten_file = os.path.basename(duong_dan)
    with open(duong_dan, "rb") as f:
        noi_dung_file = f.read()

    phan = []
    for ten, gia_tri in (("chat_id", lam_sach(chat_id)), ("caption", chu_thich_html[:1000]), ("parse_mode", "HTML")):
        phan.append(f'--{ranh_gioi}\r\nContent-Disposition: form-data; name="{ten}"\r\n\r\n{gia_tri}\r\n'.encode())
    phan.append(
        f'--{ranh_gioi}\r\nContent-Disposition: form-data; name="document"; filename="{ten_file}"\r\n'
        "Content-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet\r\n\r\n".encode()
    )
    phan.append(noi_dung_file)
    phan.append(f"\r\n--{ranh_gioi}--\r\n".encode())
    than = b"".join(phan)
    url = f"https://api.telegram.org/bot{lam_sach(token)}/sendDocument"

    def mot_lan():
        req = urllib.request.Request(url, data=than,
                                     headers={"Content-Type": f"multipart/form-data; boundary={ranh_gioi}"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                kq = json.loads(r.read().decode())
            return bool(kq.get("ok")), kq.get("description", ""), 0
        except urllib.error.HTTPError as e:
            loi, cho = _doc_loi_http(e)
            return False, loi, cho
        except Exception as e:
            return False, f"Không kết nối được Telegram: {e}", _cho_neu_rot_mang(e)

    return _gui_co_nhip(chat_id, mot_lan)


def lay_chat_id(token):
    """Đọc chat_id của người vừa nhắn cho bot (giúp người dùng khỏi phải tự tra)."""
    url = f"https://api.telegram.org/bot{lam_sach(token)}/getUpdates"
    try:
        with urllib.request.urlopen(url, timeout=20) as r:
            kq = json.loads(r.read().decode())
    except Exception as e:
        return None, f"Không đọc được: {e}"
    for u in reversed(kq.get("result", [])):
        msg = u.get("message") or u.get("channel_post") or {}
        chat = msg.get("chat") or {}
        if chat.get("id"):
            return str(chat["id"]), ""
    return None, "Chưa thấy tin nhắn nào. Hãy mở bot trên Telegram, bấm Start / nhắn 1 tin rồi thử lại."


def soan_tin(b):
    e = html.escape
    dong = ["🚚 <b>Có khách cần xe</b>"]
    if b.get("thoi_gian_dang"):
        dong.append(f"🕒 Đăng lúc {e(b['thoi_gian_dang'])}")
    if b["noi_di"] or b["noi_den"]:
        dong.append(f"📍 {e(b['noi_di'] or '?')} ➜ {e(b['noi_den'] or '?')}")
    if b["loai_xe"]:
        dong.append(f"🚛 {e(b['loai_xe'])}")
    if b["thoi_gian"]:
        dong.append(f"⏰ {e(b['thoi_gian'])}")
    if b["sdt"]:
        dong.append(f"📞 <b>{e(b['sdt'])}</b>")
    dong.append(f"👤 {e(b['nguoi_dang'] or '')} — nhóm {e(b['nhom'] or '')}")
    dong.append("")
    dong.append(e(b["noi_dung"][:1200]))
    if b["link"]:
        dong.append(f'\n<a href="{e(b["link"], quote=True)}">{"Mở bài viết" if co_link_bai(b["link"]) else "Mở nhóm (không có link bài)"}</a>')
    return "\n".join(dong)
