"""
Hamza Enhancer launcher. This is the ONLY thing packed into the .exe.
The real program lives as plain .py files in the 'app' folder next to the exe -> update = just replace files there.
"""
import os, sys, runpy, traceback
from pathlib import Path

# --- keep PyInstaller bundling everything the app folder needs (never executed) ---
import json, csv, queue, re, shutil, subprocess, threading, tempfile, uuid, io, base64, struct, collections, time, math, zipfile, ctypes, hashlib, random, datetime  # noqa
import concurrent.futures, urllib.request, urllib.error, ssl  # noqa
import tkinter, tkinter.ttk, tkinter.filedialog, tkinter.messagebox  # noqa
import PIL, PIL.Image, PIL.ImageEnhance, PIL.ImageFilter, PIL.ImageOps, PIL.ImageDraw, PIL.ImageTk, PIL.ImageCms, PIL.IptcImagePlugin  # noqa
import customtkinter  # noqa
try:
    import tkinterdnd2  # noqa
except Exception:
    pass


def main():
    if sys.stdout is None: sys.stdout = open(os.devnull, "w")
    if sys.stderr is None: sys.stderr = open(os.devnull, "w")
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    app = base / "app"
    try:
        if not (app / "main.py").exists():
            raise FileNotFoundError(f"app folder / main.py nahi mila: {app}")
        sys.path.insert(0, str(app)); os.chdir(base)
        runpy.run_path(str(app / "main.py"), run_name="__main__")
    except SystemExit:
        raise
    except BaseException:
        err = traceback.format_exc()
        try: (base / "crash.log").write_text(err, encoding="utf-8")
        except Exception: pass
        try:
            import tkinter as tk
            from tkinter import messagebox
            r = tk.Tk(); r.withdraw(); messagebox.showerror("Hamza Enhancer - error", err[-1500:] + "\n\n(crash.log file mein bhi save hai)"); r.destroy()
        except Exception:
            pass


if __name__ == "__main__":
    main()
