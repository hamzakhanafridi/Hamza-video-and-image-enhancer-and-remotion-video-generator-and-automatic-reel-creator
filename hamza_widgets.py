"""Before/After compare widget (drag the divider)."""
import tkinter as tk
from PIL import Image, ImageDraw, ImageTk


class CompareView(tk.Canvas):
    def __init__(self, master, bg="#0a0e15", **kw):
        super().__init__(master, highlightthickness=0, bg=bg, **kw)
        self.before = self.after_img = None
        self.split, self.mode, self._ph = 0.5, "fit", None
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<Button-1>", self._drag)
        self.bind("<B1-Motion>", self._drag)

    def set_images(self, before, after=None):
        self.before, self.after_img = before, after
        self.redraw()

    def set_mode(self, mode):
        self.mode = mode
        self.redraw()

    def _drag(self, e):
        if self._ox is None:
            return
        self.split = min(1.0, max(0.0, (e.x - self._ox) / max(1, self._cw)))
        self.redraw()

    _ox, _cw = None, 1

    def redraw(self):
        self.delete("all")
        W, H = self.winfo_width(), self.winfo_height()
        if W < 30 or H < 30:
            return
        if self.before is None:
            self._ox = None
            self.create_text(W // 2, H // 2, text="Preview yahan dikhega\n(file select karein ya conversion chalayein)", fill="#5b6679", justify="center", font=("Segoe UI", 10))
            return
        b, a = self.before, self.after_img or self.before
        if self.mode == "100" and self.after_img is not None:
            aw, ah = a.size
            w, h = min(W, aw), min(H, ah)
            x0, y0 = (aw - w) // 2, (ah - h) // 2
            ac = a.crop((x0, y0, x0 + w, y0 + h))
            sx, sy = b.width / aw, b.height / ah
            bc = b.crop((int(x0 * sx), int(y0 * sy), max(int(x0 * sx) + 1, int((x0 + w) * sx)), max(int(y0 * sy) + 1, int((y0 + h) * sy)))).resize((w, h), Image.BICUBIC)
        else:
            s = min(W / b.width, H / b.height)
            w, h = max(2, int(b.width * s)), max(2, int(b.height * s))
            bc, ac = b.resize((w, h), Image.BILINEAR), a.resize((w, h), Image.BILINEAR)
        x = int(self.split * w)
        comp = ac.copy()
        comp.paste(bc.crop((0, 0, x, h)), (0, 0))
        d = ImageDraw.Draw(comp)
        d.line([(x, 0), (x, h)], fill=(255, 255, 255), width=2)
        d.ellipse([x - 9, h // 2 - 9, x + 9, h // 2 + 9], fill=(47, 129, 247), outline=(255, 255, 255), width=2)
        for txt, tx in (("BEFORE", 6), ("AFTER", w - 52)):
            d.rectangle([tx - 3, 5, tx + 48, 21], fill=(0, 0, 0))
            d.text((tx, 7), txt, fill=(255, 255, 255))
        self._ph = ImageTk.PhotoImage(comp)
        self._ox, self._cw = (W - w) // 2, w
        self.create_image(W // 2, H // 2, image=self._ph)
