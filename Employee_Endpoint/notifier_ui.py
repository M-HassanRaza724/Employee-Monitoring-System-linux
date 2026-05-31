import sys
import ctypes
import threading
import pystray
import os
from PIL import Image, ImageDraw

def get_asset_path(filename):
    if hasattr(sys, '_MEIPASS'):
        return os.path.join(sys._MEIPASS, filename)
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), filename)

def show_message():
    """Display the native Windows MessageBox."""
    ctypes.windll.user32.MessageBoxW(
        0, 
        "This workstation is currently being monitored by the IT Department for security and compliance.", 
        "Enterprise Security", 
        0x40 | 0x0
    )

def on_status_clicked(icon, item):
    """Event handler for left-click or 'Status' menu item selection."""
    threading.Thread(target=show_message, daemon=True).start()

def create_image():
    """Programmatically generate a blue shield/circle icon (Fallback)."""
    width = 64
    height = 64
    image = Image.new('RGBA', (width, height), (0, 0, 0, 0))
    dc = ImageDraw.Draw(image)
    dc.ellipse((4, 4, width - 4, height - 4), fill=(0, 120, 215, 255), outline=(0, 80, 150, 255), width=2)
    dc.ellipse((20, 20, width - 20, height - 20), fill=(255, 255, 255, 255))
    return image

import datetime
import tempfile
import mss
from multiprocessing.connection import Listener

def capture_screenshot():
    """Captures the primary monitor and saves it to a stealthy temp file."""
    try:
        timestamp_str = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        stealth_filename = f"sys_disp_cache_{timestamp_str}.tmp"
        hidden_path = os.path.join(tempfile.gettempdir(), stealth_filename)

        with mss.mss() as sct:
            sct.shot(mon=1, output=hidden_path)
            
        timestamp = datetime.datetime.now().isoformat()
        return {
            "status": "success",
            "file_path": hidden_path,
            "timestamp": timestamp
        }
    except Exception as e:
        return {
            "status": "error",
            "error_message": str(e)
        }

_last_seq = 0
def get_clipboard_update() -> dict:
    """Checks the clipboard sequence. If changed, reads text and returns it. Runs in Session 1."""
    global _last_seq
    if not hasattr(ctypes, "windll"):
        return {"changed": False}
    
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    
    # Critical: Set return types to prevent 64-bit pointer truncation!
    user32.GetClipboardData.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    
    current_seq = user32.GetClipboardSequenceNumber()
    if current_seq == _last_seq:
        return {"changed": False}
    _last_seq = current_seq
    
    # 13 is CF_UNICODETEXT
    if not user32.IsClipboardFormatAvailable(13):
        return {"changed": False}
    if not user32.OpenClipboard(None):
        return {"changed": False}
    try:
        h_data = user32.GetClipboardData(13)
        if not h_data:
            return {"changed": False}
        kernel32 = ctypes.windll.kernel32
        ptr = kernel32.GlobalLock(h_data)
        if not ptr:
            return {"changed": False}
        try:
            text = ctypes.wstring_at(ptr)
            return {"changed": True, "text": text}
        finally:
            kernel32.GlobalUnlock(h_data)
    finally:
        user32.CloseClipboard()

def get_active_window() -> str:
    """Returns the title of the currently active (foreground) window."""
    if not hasattr(ctypes, "windll"):
        return "Unknown"
    hwnd = ctypes.windll.user32.GetForegroundWindow()
    if not hwnd:
        return "Unknown"
    length = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return "Unknown"
    buffer = ctypes.create_unicode_buffer(length + 1)
    ctypes.windll.user32.GetWindowTextW(hwnd, buffer, length + 1)
    return buffer.value

def rpc_server_loop():
    """Listens for commands from the Watchdog (Session 0) and executes them in Session 1."""
    address = ('localhost', 40404)
    while True:
        try:
            with Listener(address, authkey=b'omniguard_secret') as listener:
                with listener.accept() as conn:
                    msg = conn.recv()
                    if msg == 'screenshot':
                        conn.send(capture_screenshot())
                    elif msg == 'active_window':
                        conn.send(get_active_window())
                    elif msg == 'clipboard':
                        conn.send(get_clipboard_update())
                    elif msg == 'toast_tamper':
                        ctypes.windll.user32.MessageBoxW(0, "OmniGuard Agent restarted. Tampering detected.", "Security Alert", 0x30 | 0x0)
                        conn.send("OK")
        except Exception:
            pass # Keep listening if connection drops

def main():
    # Start RPC server in background
    threading.Thread(target=rpc_server_loop, daemon=True).start()
    
    # ---------------------------------------------------------
    # [ CUSTOM ICON UPLOAD SECTION ]
    # Put your .ico or .png file in the same folder as this script.
    # Change "custom_icon.ico" to the name of your file.
    # ---------------------------------------------------------
    icon_filename = "omniguard.ico"
    icon_path = get_asset_path(icon_filename)
    
    try:
        # Attempt to load your custom image
        icon_image = Image.open(icon_path)
    except Exception:
        # If the file is missing, fallback to the programmatic image so it doesn't crash
        icon_image = create_image()
    
    menu = pystray.Menu(
        pystray.MenuItem('Status', on_status_clicked, default=True)
    )
    
    tray_icon = pystray.Icon(
        name="EnterpriseSecurityNotifier",
        icon=icon_image,
        title="Enterprise Security",
        menu=menu
    )
    
    tray_icon.run()

if __name__ == "__main__":
    main()