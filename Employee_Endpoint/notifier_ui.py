import sys
import ctypes
import threading
import pystray
import os
from PIL import Image, ImageDraw

def get_asset_path(filename):
    if hasattr(sys, 'frozen') or '__compiled__' in globals():
        return os.path.join(os.path.dirname(sys.executable), filename)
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

def main():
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
