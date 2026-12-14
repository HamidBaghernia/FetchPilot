"""FetchPilot identity and bundled desktop icon (no extra runtime dependencies)."""
from pathlib import Path
import sys
import tkinter as tk

APP_NAME = 'FetchPilot'
VERSION = '2.3.3'
CONTACT_EMAIL = 'baghernia@gmail.com'
CONTACT_URL = f'mailto:{CONTACT_EMAIL}?subject=FetchPilot%20feedback'
DESCRIPTION = 'Universal Download Manager'
TAGLINE = 'Download. Resume. Schedule. Archive.'
APP_USER_MODEL_ID = 'FetchPilot.UniversalDownloadManager'
ASSETS = Path(__file__).resolve().parent / 'assets'


def set_process_identity():
    """Set Windows shell identity before creating the first Tk window."""
    if sys.platform == 'win32':
        import ctypes
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
        except (AttributeError, OSError):
            pass


def apply_window_icon(root):
    """Set the application icon and inherit it in dialogs; return header image."""
    images = [tk.PhotoImage(master=root, file=str(ASSETS / f'fetchpilot-{n}.png'))
              for n in (16, 32, 48, 256)]
    root.iconphoto(True, *images)
    if sys.platform == 'win32':
        try:
            root.iconbitmap(default=str(ASSETS / 'fetchpilot.ico'))
        except tk.TclError:
            pass  # PNG icon remains available.
    root._fetchpilot_icons = images  # keep Tcl images alive for the window lifetime
    return images[1]
