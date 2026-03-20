"""
macOS-style Shake-to-Find Cursor for Windows 10
鼠标来回晃动时显示放大箭头光标，停下后缩小淡出

双击运行 | 托盘右键退出 | Ctrl+Alt+Q 退出
自动退出默认禁用（AUTO_EXIT_MINUTES=0）
"""

import win32api
import win32con
import win32gui
import ctypes
import struct
import threading
import subprocess
import time
import sys
import atexit

# ── GDI setup ────────────────────────────────────────────────

gdi32 = ctypes.windll.gdi32
user32 = ctypes.windll.user32

gdi32.CreateDIBSection.restype = ctypes.c_void_p
gdi32.CreateDIBSection.argtypes = [
    ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint,
    ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p, ctypes.c_uint
]
gdi32.SelectObject.restype = ctypes.c_void_p
gdi32.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
gdi32.CreateCompatibleDC.restype = ctypes.c_void_p
gdi32.CreateCompatibleDC.argtypes = [ctypes.c_void_p]

# ── GDI+ ─────────────────────────────────────────────────────

gdiplus = ctypes.windll.gdiplus
REAL = ctypes.c_float

class GdiplusStartupInput(ctypes.Structure):
    _fields_ = [
        ("GdiplusVersion", ctypes.c_uint32),
        ("DebugEventCallback", ctypes.c_void_p),
        ("SuppressBackgroundThread", ctypes.c_int),
        ("SuppressExternalCodecs", ctypes.c_int),
    ]

gdi_token = ctypes.c_ulong()
gdiplus.GdiplusStartup(ctypes.byref(gdi_token), ctypes.byref(GdiplusStartupInput(1, None, 0, 0)), None)

# ── Structures ───────────────────────────────────────────────

class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

class SIZE(ctypes.Structure):
    _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]

class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("Op", ctypes.c_byte), ("Flags", ctypes.c_byte),
                ("Alpha", ctypes.c_byte), ("Format", ctypes.c_byte)]

class PointF(ctypes.Structure):
    _fields_ = [("X", REAL), ("Y", REAL)]

# ── Config ───────────────────────────────────────────────────

SAMPLE_INTERVAL = 0.016      # 采样间隔（秒）
HOLD_TIME = 1.0              # 显示持续秒数
FADE_IN_SPEED = 0.25          # 淡入速度
FADE_OUT_SPEED = 0.1        # 淡出速度
GROW_SPEED = 0.15             # 放大动画速度

CURSOR_MIN_SIZE = 32         # 初始大小
CURSOR_MAX_SIZE = 100        # 放大后尺寸
OVERLAY_SIZE = 120           # 窗口大小
AUTO_EXIT_MINUTES = 0        # 空闲自动退出（分钟），0=禁用

BMP_HEADER = struct.pack('IiiHHIIiiII', 40, OVERLAY_SIZE, -OVERLAY_SIZE, 1, 32, 0, 0, 0, 0, 0, 0)

# ── 隐藏/恢复系统光标 ────────────────────────────────────────

CURSOR_IDS = [32512, 32513, 32514, 32515, 32516, 32642, 32643, 32644, 32645, 32646, 32648, 32649, 32650]

user32.CreateCursor.restype = ctypes.c_void_p
user32.SetSystemCursor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
user32.CopyIcon.restype = ctypes.c_void_p
user32.CopyIcon.argtypes = [ctypes.c_void_p]

_blank_and = (ctypes.c_byte * 4)(0xFF, 0, 0, 0)
_blank_xor = (ctypes.c_byte * 4)(0, 0, 0, 0)
_blank_cursor = user32.CreateCursor(None, 0, 0, 1, 1, _blank_and, _blank_xor)

def hide_system_cursor():
    for cid in CURSOR_IDS:
        h = user32.CopyIcon(_blank_cursor)
        if h:
            user32.SetSystemCursor(h, cid)

def restore_system_cursor():
    user32.SystemParametersInfoW(0x0057, 0, None, 0x02)

atexit.register(restore_system_cursor)

# ── 防重复运行 ───────────────────────────────────────────────

kernel32 = ctypes.windll.kernel32
_mutex = kernel32.CreateMutexW(None, True, "CursorHighlightMutex")
if kernel32.GetLastError() == 183:
    sys.exit(0)

# ── 启动通知 ─────────────────────────────────────────────────

def show_notification(title, msg):
    ps = f'''
[void][System.Reflection.Assembly]::LoadWithPartialName("System.Windows.Forms")
$n = New-Object System.Windows.Forms.NotifyIcon
$n.Icon = [System.Drawing.SystemIcons]::Information
$n.Visible = $true
$n.BalloonTipTitle = "{title}"
$n.BalloonTipText = "{msg}"
$n.ShowBalloonTip(3000)
Start-Sleep -Seconds 4
$n.Dispose()
'''
    subprocess.Popen(
        ["powershell", "-WindowStyle", "Hidden", "-Command", ps],
        creationflags=0x08000000
    )

# ── Main ─────────────────────────────────────────────────────

class CursorHighlight:
    WM_TRAY = win32con.WM_USER + 20
    TRAY_ID = 1
    HOTKEY_ID = 1

    WM_WTSSESSION_CHANGE = 0x02B1
    WTS_SESSION_LOCK = 0x7
    WTS_SESSION_UNLOCK = 0x8

    def __init__(self):
        self.last_trigger = time.time()
        self.running = True
        self.alpha = 0.0
        self.target_alpha = 0.0
        self.cursor_size = CURSOR_MIN_SIZE
        self.target_size = CURSOR_MIN_SIZE
        self.cursor_hidden = False
        self.session_locked = False

        # 覆盖窗口
        wc = win32gui.WNDCLASS()
        wc.lpszClassName = "CursorRingOverlay"
        wc.lpfnWndProc = {win32con.WM_DESTROY: lambda h, m, w, l: 0}
        wc.hInstance = win32api.GetModuleHandle(None)
        atom = win32gui.RegisterClass(wc)

        self.hwnd = win32gui.CreateWindowEx(
            win32con.WS_EX_LAYERED | win32con.WS_EX_TRANSPARENT |
            win32con.WS_EX_TOPMOST | win32con.WS_EX_TOOLWINDOW,
            atom, "CursorRingOverlay", win32con.WS_POPUP,
            0, 0, OVERLAY_SIZE, OVERLAY_SIZE, 0, 0, wc.hInstance, None
        )

        # 托盘窗口
        wc2 = win32gui.WNDCLASS()
        wc2.lpszClassName = "CursorRingTray"
        wc2.lpfnWndProc = {
            self.WM_TRAY: self._on_tray,
            0x0312: self._on_hotkey,
            win32con.WM_COMMAND: self._on_command,
            self.WM_WTSSESSION_CHANGE: self._on_session_change,
            win32con.WM_DESTROY: lambda h, m, w, l: (win32gui.PostQuitMessage(0), 0)[-1],
        }
        wc2.hInstance = wc.hInstance
        atom2 = win32gui.RegisterClass(wc2)

        self.tray_hwnd = win32gui.CreateWindowEx(
            0, atom2, "", 0, 0, 0, 0, 0, 0, 0, wc.hInstance, None
        )

        # 监听锁屏/解锁事件
        ctypes.windll.wtsapi32.WTSRegisterSessionNotification(
            self.tray_hwnd, 0  # NOTIFY_FOR_THIS_SESSION
        )

        ctypes.windll.user32.RegisterHotKey(
            self.tray_hwnd, self.HOTKEY_ID,
            win32con.MOD_CONTROL | win32con.MOD_ALT, ord('Q')
        )

        icon = win32gui.LoadIcon(0, win32con.IDI_APPLICATION)
        nid = (self.tray_hwnd, self.TRAY_ID,
               win32gui.NIF_ICON | win32gui.NIF_MESSAGE | win32gui.NIF_TIP,
               self.WM_TRAY, icon, "Cursor Highlight - 右键退出")
        win32gui.Shell_NotifyIcon(win32gui.NIM_ADD, nid)

    def _on_tray(self, hwnd, msg, wp, lp):
        if lp == win32con.WM_RBUTTONUP:
            menu = win32gui.CreatePopupMenu()
            win32gui.AppendMenu(menu, win32con.MF_STRING, 1001, "退出 Cursor Highlight")
            pos = win32api.GetCursorPos()
            win32gui.SetForegroundWindow(hwnd)
            win32gui.TrackPopupMenu(menu, win32con.TPM_LEFTALIGN, pos[0], pos[1], 0, hwnd, None)
            win32gui.PostMessage(hwnd, win32con.WM_NULL, 0, 0)
        return 0

    def _on_command(self, hwnd, msg, wp, lp):
        if win32api.LOWORD(wp) == 1001:
            self._quit()
        return 0

    def _on_session_change(self, hwnd, msg, wp, lp):
        if wp == self.WTS_SESSION_LOCK:
            self.session_locked = True
        elif wp == self.WTS_SESSION_UNLOCK:
            self.session_locked = False
        return 0

    def _on_hotkey(self, hwnd, msg, wp, lp):
        if wp == self.HOTKEY_ID:
            self._quit()
        return 0

    def _quit(self):
        self.running = False
        if self.cursor_hidden:
            restore_system_cursor()
            self.cursor_hidden = False
        nid = (self.tray_hwnd, self.TRAY_ID, 0, 0, 0, "")
        try:
            win32gui.Shell_NotifyIcon(win32gui.NIM_DELETE, nid)
        except Exception:
            pass
        try:
            ctypes.windll.wtsapi32.WTSUnRegisterSessionNotification(self.tray_hwnd)
        except Exception:
            pass
        ctypes.windll.user32.UnregisterHotKey(self.tray_hwnd, self.HOTKEY_ID)
        win32gui.DestroyWindow(self.tray_hwnd)

    def _draw_cursor(self, cx, cy):
        """在鼠标位置绘制放大版矢量箭头光标（动态大小）"""
        if self.alpha < 0.01:
            win32gui.ShowWindow(self.hwnd, win32con.SW_HIDE)
            if self.cursor_hidden:
                restore_system_cursor()
                self.cursor_hidden = False
            return

        # alpha > 0.5 时隐藏系统光标，< 0.05 时恢复（有滞后避免闪烁）
        if self.alpha > 0.5 and not self.cursor_hidden:
            hide_system_cursor()
            self.cursor_hidden = True
        elif self.alpha < 0.05 and self.cursor_hidden:
            restore_system_cursor()
            self.cursor_hidden = False

        size = OVERLAY_SIZE
        s = int(self.cursor_size)  # 当前动画尺寸（转int）
        pad = (size - s) // 2

        # 窗口定位：箭头尖端 (12,4) 对齐到鼠标位置
        tip_x = int(pad + 12 / 128.0 * s)
        tip_y = int(pad + 4 / 128.0 * s)
        win32gui.SetWindowPos(
            self.hwnd, win32con.HWND_TOPMOST,
            cx - tip_x, cy - tip_y, size, size,
            win32con.SWP_NOACTIVATE | win32con.SWP_SHOWWINDOW
        )

        hdc_scr = win32gui.GetDC(0)
        hdc_mem = win32gui.CreateCompatibleDC(hdc_scr)

        bits = ctypes.c_void_p()
        hbmp = gdi32.CreateDIBSection(hdc_mem, BMP_HEADER, 0, ctypes.byref(bits), None, 0)
        old = gdi32.SelectObject(hdc_mem, hbmp)

        # GDI+ 矢量绘制（基于 SVG path 坐标）
        g = ctypes.c_void_p()
        gdiplus.GdipCreateFromHDC(hdc_mem, ctypes.byref(g))
        gdiplus.GdipSetSmoothingMode(g, 4)  # AntiAlias

        a = int(self.alpha * 255)

        # viewBox 128x128
        raw = [(12,4),(12,90),(32,72),(46,100),(64,94),(50,68),(80,66)]

        n = len(raw)
        pts = (PointF * n)()
        for i, (rx, ry) in enumerate(raw):
            pts[i].X = REAL(pad + rx / 128.0 * s)
            pts[i].Y = REAL(pad + ry / 128.0 * s)

        # 白色填充
        brush = ctypes.c_void_p()
        gdiplus.GdipCreateSolidFill((a << 24) | 0xFFFFFF, ctypes.byref(brush))
        gdiplus.GdipFillPolygon(g, brush, pts, n, 0)
        gdiplus.GdipDeleteBrush(brush)

        # 黑色边框
        pen = ctypes.c_void_p()
        gdiplus.GdipCreatePen1((a << 24) | 0x000000, REAL(2.0), 2, ctypes.byref(pen))
        gdiplus.GdipSetPenLineJoin(pen, 0)  # MiterJoin
        gdiplus.GdipDrawPolygon(g, pen, pts, n)
        gdiplus.GdipDeletePen(pen)

        gdiplus.GdipDeleteGraphics(g)

        # 更新窗口
        pt_dst = POINT(cx - tip_x, cy - tip_y)
        pt_src = POINT(0, 0)
        sz = SIZE(size, size)
        blend = BLENDFUNCTION(0, 0, 255, 1)

        ctypes.windll.user32.UpdateLayeredWindow(
            self.hwnd, hdc_scr,
            ctypes.byref(pt_dst), ctypes.byref(sz),
            hdc_mem, ctypes.byref(pt_src),
            0, ctypes.byref(blend), 2
        )

        gdi32.SelectObject(hdc_mem, old)
        gdi32.DeleteObject(hbmp)
        win32gui.DeleteDC(hdc_mem)
        win32gui.ReleaseDC(0, hdc_scr)

    def _tracking_loop(self):
        fade_until = 0

        # 每 50ms 采样一次位置，计算段方向
        WINDOW = 0.05  # 50ms 一个方向段
        segments = []   # 记录最近的方向段 [(time, dx_sum, dy_sum), ...]

        seg_dx = 0
        seg_dy = 0
        seg_start = time.perf_counter()
        while self.running:
            time.sleep(SAMPLE_INTERVAL)

            # 锁屏时完全不处理，防止隐藏光标却画不出覆盖层
            if self.session_locked:
                if self.cursor_hidden:
                    try:
                        restore_system_cursor()
                    except Exception:
                        pass
                    self.cursor_hidden = False
                self.alpha = 0.0
                self.target_alpha = 0.0
                self.cursor_size = CURSOR_MIN_SIZE
                self.target_size = CURSOR_MIN_SIZE
                if hasattr(self, '_prev_pos'):
                    del self._prev_pos
                segments.clear()
                time.sleep(1)
                continue

            try:
                cx, cy = win32api.GetCursorPos()
            except Exception:
                time.sleep(1)
                continue

            if not hasattr(self, '_prev_pos'):
                self._prev_pos = (cx, cy)
                continue

            px, py = self._prev_pos
            self._prev_pos = (cx, cy)

            seg_dx += cx - px
            seg_dy += cy - py

            now = time.perf_counter()
            if now - seg_start >= WINDOW:
                # 完成一个段，只记录有明显移动的段
                if abs(seg_dx) > 15 or abs(seg_dy) > 15:
                    segments.append((time.time(), seg_dx, seg_dy))
                seg_dx = 0
                seg_dy = 0
                seg_start = now

            # 只保留最近 0.5 秒的段
            cutoff = time.time() - 0.5
            segments = [s for s in segments if s[0] > cutoff]

            # 统计方向反转次数（相邻段的主方向相反）
            reversals = 0
            for i in range(1, len(segments)):
                _, pdx, pdy = segments[i - 1]
                _, cdx, cdy = segments[i]
                # 水平反转
                if pdx * cdx < 0 and abs(pdx) > 15 and abs(cdx) > 15:
                    reversals += 1
                # 垂直反转
                elif pdy * cdy < 0 and abs(pdy) > 15 and abs(cdy) > 15:
                    reversals += 1

            # 1 秒内 5 次方向反转 = 来回晃动
            if reversals >= 5:
                self.target_alpha = 1.0
                self.target_size = CURSOR_MAX_SIZE
                fade_until = time.time() + HOLD_TIME
                self.last_trigger = time.time()

            # 持续时间到 → 淡出+缩小
            if time.time() > fade_until:
                self.target_alpha = 0.0
                self.target_size = CURSOR_MIN_SIZE

            # 平滑 alpha
            if self.target_alpha > self.alpha:
                self.alpha = min(1.0, self.alpha + FADE_IN_SPEED)
            elif self.target_alpha < self.alpha:
                self.alpha = max(0.0, self.alpha - FADE_OUT_SPEED)

            # 平滑 cursor_size 动画
            self.cursor_size += (self.target_size - self.cursor_size) * GROW_SPEED

            try:
                self._draw_cursor(cx, cy)
            except Exception:
                pass

            # 自动退出
            if AUTO_EXIT_MINUTES > 0:
                if time.time() - self.last_trigger > AUTO_EXIT_MINUTES * 60:
                    self.running = False
                    win32gui.PostMessage(self.tray_hwnd, win32con.WM_CLOSE, 0, 0)
                    return

    def run(self):
        show_notification(
            "Cursor Highlight Running",
            "Shake mouse to highlight | Ctrl+Alt+Q to quit"
        )
        threading.Thread(target=self._tracking_loop, daemon=True).start()
        win32gui.PumpMessages()
        self.running = False


if __name__ == "__main__":
    app = CursorHighlight()
    app.run()
