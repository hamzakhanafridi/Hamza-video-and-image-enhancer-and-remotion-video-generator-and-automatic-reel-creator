"""
Hamza Enhancer and Metadata Generator - GUI
"""
import json, os, queue, re, shutil, subprocess, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
import tkinter as tk
import customtkinter as ctk
from PIL import ImageTk

import hamza_core as core
import hamza_meta as meta
import hamza_tools as tools
import hamza_remotion as remo
import hamza_events as events
from hamza_widgets import CompareView

try:
    from tkinterdnd2 import TkinterDnD, DND_FILES

    class Base(ctk.CTk, TkinterDnD.DnDWrapper):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.TkdndVersion = TkinterDnD._require(self)
    HAS_DND = True
except Exception:
    Base, HAS_DND = ctk.CTk, False

BG, CARD, CARD2, ACC, GREEN, GOLD, RED, TXT, MUT = "#12101b", "#1c1929", "#2a2540", "#7c5cff", "#0fa978", "#ffb84d", "#e5486b", "#f4f2ff", "#a59fc0"
HOVER = "#6a47f5"
for _w, _c in {"CTkButton": {"fg_color": ACC, "hover_color": HOVER}, "CTkOptionMenu": {"fg_color": CARD2, "button_color": ACC, "button_hover_color": HOVER},
               "CTkComboBox": {"button_color": ACC, "border_color": CARD2}, "CTkSwitch": {"progress_color": ACC}, "CTkCheckBox": {"fg_color": ACC, "hover_color": HOVER},
               "CTkSegmentedButton": {"selected_color": ACC, "selected_hover_color": HOVER, "unselected_color": CARD2, "fg_color": CARD2},
               "CTkProgressBar": {"progress_color": ACC}, "CTkSlider": {"progress_color": ACC, "button_color": ACC, "button_hover_color": HOVER},
               "CTkEntry": {"fg_color": "#14121f", "border_color": "#3b3458"}, "CTkRadioButton": {"fg_color": ACC, "hover_color": HOVER}}.items():
    ctk.ThemeManager.theme.get(_w, {}).update(_c)
CONFIG = Path.home() / ".hamza_enhancer_v3.json"
NAMING = ["Original name + _ENHANCED_<res>", "Exact original name", "Sequential (Video_1 / Image_1)"]
QUALITY = ["Very high (CRF 15)", "High (CRF 18)", "Balanced (CRF 22)"]
ENGINES = {"Real-ESRGAN AI": "esrgan", "Fast Sharpen (no AI)": "cas"}
SPEED_HINT = {"Turbo": "Sabse tez: chhota AI model + smart resize + GPU encoder. Stock files ke liye kaafi.",
              "Balanced": "Tez + achhi detail: illustration/vector/photo sab ke liye.",
              "Max Quality": "Sabse best detail, lekin 5-10x slow. Sirf zaroori files par."}
TOOLS = ["Image Convert", "Video Compress", "Video Split", "Frames", "Duplicates", "Strip Metadata"]
MAIN_FILE = Path(__file__).resolve()


def bar(f, n=10):
    k = int(max(0, min(1, f)) * n)
    return "█" * k + "░" * (n - k)


class App(Base):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("dark")
        self.title(f"Hamza Enhancer and Metadata Generator  v{core.APP_VERSION}")
        self.configure(fg_color=BG)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w, h = min(1340, sw - 10), min(800, sh - 60)
        self.geometry(f"{w}x{h}+{max(0, (sw - w) // 2)}+{max(0, (sh - h) // 3)}")
        self.minsize(1000, 640)
        if sys.platform == "win32":
            self.after(150, lambda: self.state("zoomed"))
        try: self.cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
        except Exception: self.cfg = {}
        self.vars, self.items, self.running = {}, [], False
        self.ctx = core.Ctx(self.log)
        self.uiq = queue.Queue()
        self.gpu, self.meta_rows, self.page, self.thumbs, self.cur_job = None, [], "enhance", {}, None
        self.style_tree()
        self.grid_columnconfigure(1, weight=1); self.grid_rowconfigure(0, weight=1)
        self.build_sidebar(); self.build_main()
        self.show_page("enhance")
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(80, self.pump)
        self.log("Software tayyar. Files import karein (ya drag & drop), phir START dabayein.")
        if not core.FFMPEG: self.log("WARNING: ffmpeg.exe nahi mila (software folder mein hona chahiye).")
        if core.find_esrgan(): threading.Thread(target=self.detect_gpu, daemon=True).start()
        else: self.gpu_lbl.configure(text="Real-ESRGAN engine nahi mila", text_color=RED)

    # ------------------------------------------------------------ plumbing
    def ui(self, fn, *a):
        self.uiq.put((fn, a))

    def pump(self):
        try:
            for _ in range(300):
                fn, a = self.uiq.get_nowait()
                try: fn(*a)
                except Exception: pass
        except queue.Empty:
            pass
        self.after(80, self.pump)

    def var(self, key, default):
        cls = (tk.BooleanVar if isinstance(default, bool) else tk.IntVar if isinstance(default, int)
               else tk.DoubleVar if isinstance(default, float) else tk.StringVar)
        try: v = cls(value=self.cfg.get(key, default))
        except Exception: v = cls(value=default)
        self.vars[key] = v
        return v

    def save_cfg(self):
        d = {k: v.get() for k, v in self.vars.items()}
        for n, p in self.prov.items(): d[f"keys_{n}"] = p["keys"].get("1.0", "end").strip()
        try: CONFIG.write_text(json.dumps(d), encoding="utf-8")
        except Exception: pass

    def on_close(self):
        self.ctx.kill(); self.save_cfg(); self.destroy(); os._exit(0)

    def log(self, msg):
        def w():
            self.logbox.configure(state="normal"); self.logbox.insert("end", f"[{time.strftime('%H:%M:%S')}] {msg}\n")
            self.logbox.see("end"); self.logbox.configure(state="disabled")
        self.ui(w)

    def style_tree(self):
        st = ttk.Style(self); st.theme_use("clam")
        st.configure("Treeview", background=CARD, fieldbackground=CARD, foreground=TXT, rowheight=48, borderwidth=0, font=("Segoe UI", 10))
        st.configure("Treeview.Heading", background=CARD2, foreground=GOLD, font=("Segoe UI", 9, "bold"), borderwidth=0, relief="flat")
        st.map("Treeview", background=[("selected", ACC)], foreground=[("selected", "white")])
        st.map("Treeview.Heading", background=[("active", CARD2)])
        st.configure("Vertical.TScrollbar", background=CARD2, troughcolor=CARD, bordercolor=CARD, arrowcolor=MUT)

    def card(self, parent, title=None, **kw):
        f = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=12, **kw)
        if title: ctk.CTkLabel(f, text=title, text_color=GOLD, font=("Segoe UI", 13, "bold")).pack(anchor="w", padx=12, pady=(8, 2))
        return f

    def seg(self, parent, values, var, command=None, width=None):
        return ctk.CTkSegmentedButton(parent, values=values, variable=var, command=command, selected_color=ACC, unselected_color=CARD2,
                                      fg_color=CARD2, font=("Segoe UI", 12, "bold"), **({"width": width} if width else {}))

    # ------------------------------------------------------------ sidebar
    def build_sidebar(self):
        sb = ctk.CTkFrame(self, fg_color=CARD, corner_radius=0, width=190); sb.grid(row=0, column=0, sticky="nsew"); sb.grid_propagate(False)
        ctk.CTkLabel(sb, text="HAMZA", font=("Segoe UI", 30, "bold"), text_color="white").pack(anchor="w", padx=16, pady=(14, 0))
        ctk.CTkLabel(sb, text="ENHANCER", font=("Segoe UI", 16, "bold"), text_color=ACC).pack(anchor="w", padx=16)
        ctk.CTkLabel(sb, text=f"& Metadata Generator  v{core.APP_VERSION}", font=("Segoe UI", 10), text_color=MUT).pack(anchor="w", padx=16, pady=(0, 10))
        self.nav = {}
        for key, label in (("enhance", "⚡  AI Enhance"), ("auto", "🚀  Full Auto"), ("meta", "🏷  Metadata"), ("tools", "🧰  Toolbox"),
                           ("mute", "🔇  Mute & Rename"), ("adobe", "✅  Stock Check"), ("about", "ℹ  About / Update"), ("remotion", "🎬  Remotion Studio"), ("reels", "📱  Reels Studio"), ("events", "📅  Events & Sales")):
            b = ctk.CTkButton(sb, text=label, anchor="w", height=34, corner_radius=8, fg_color="transparent", hover_color=CARD2,
                              font=("Segoe UI", 13, "bold"), command=lambda k=key: self.show_page(k))
            b.pack(fill="x", padx=10, pady=1); self.nav[key] = b
        ctk.CTkLabel(sb, text="GPU", text_color=GOLD, font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=16, pady=(14, 0))
        self.gpu_lbl = ctk.CTkLabel(sb, text="detecting...", text_color=MUT, wraplength=165, justify="left", font=("Segoe UI", 11))
        self.gpu_lbl.pack(anchor="w", padx=16)
        ctk.CTkButton(sb, text="Re-detect GPU", height=26, fg_color=CARD2, hover_color=ACC, command=lambda: threading.Thread(target=self.detect_gpu, daemon=True).start()).pack(fill="x", padx=14, pady=6)

    # ------------------------------------------------------------ main area
    def build_main(self):
        m = ctk.CTkFrame(self, fg_color=BG, corner_radius=0); m.grid(row=0, column=1, sticky="nsew", padx=10, pady=8)
        m.grid_columnconfigure(0, weight=1); m.grid_rowconfigure(0, weight=2, minsize=190); m.grid_rowconfigure(1, weight=5, minsize=240)
        top = ctk.CTkFrame(m, fg_color="transparent"); top.grid(row=0, column=0, sticky="nsew", pady=(0, 6))
        top.grid_columnconfigure(0, weight=1); top.grid_rowconfigure(0, weight=1)
        self.build_queue(top); self.build_live(top); self.build_pages(m); self.build_controls(m)

    def build_queue(self, m):
        q = self.card(m); q.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        head = ctk.CTkFrame(q, fg_color="transparent"); head.pack(fill="x", padx=10, pady=(8, 4))
        ctk.CTkLabel(head, text="Media Queue", text_color=GOLD, font=("Segoe UI", 14, "bold")).pack(side="left")
        self.qcount = ctk.CTkLabel(head, text="0 files", text_color=MUT); self.qcount.pack(side="left", padx=10)
        for txt, cmd, col in (("Clear", self.clear_queue, RED), ("Remove", self.remove_sel, CARD2), ("Folder", self.import_folder, CARD2), ("+ Files", self.import_files, ACC)):
            ctk.CTkButton(head, text=txt, width=70, height=28, fg_color=col, hover_color="#453c68" if col == CARD2 else None, command=cmd).pack(side="right", padx=2)
        body = ctk.CTkFrame(q, fg_color="transparent"); body.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.tree = ttk.Treeview(body, columns=("type", "res", "size", "status"), show="tree headings", selectmode="extended")
        for c, t, w, st in (("#0", "File", 250, True), ("type", "Type", 52, False), ("res", "Resolution", 110, False), ("size", "Size", 70, False), ("status", "Progress / Status", 300, True)):
            self.tree.heading(c, text=t); self.tree.column(c, width=w, anchor="w", stretch=st)
        sb = ttk.Scrollbar(body, command=self.tree.yview); self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True); sb.pack(side="left", fill="y")
        self.tree.tag_configure("done", foreground="#4ade80"); self.tree.tag_configure("fail", foreground="#ff6b6b")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.on_select())
        self.tree.bind("<Double-1>", lambda e: self.open_preview())
        if HAS_DND:
            try:
                self.tree.drop_target_register(DND_FILES)
                self.tree.dnd_bind("<<Drop>>", lambda e: self.add_paths(self.tk.splitlist(e.data)))
            except Exception: pass

    def build_live(self, m):
        lv = self.card(m, width=330); lv.grid(row=0, column=1, sticky="nsew"); lv.grid_propagate(False)
        ctk.CTkLabel(lv, text="⚡ Live Conversion", text_color=GOLD, font=("Segoe UI", 14, "bold")).pack(anchor="w", padx=12, pady=(8, 2))
        self.cmp = CompareView(lv, height=130); self.cmp.pack(fill="both", expand=True, padx=10, pady=2)
        self.live_name = ctk.CTkLabel(lv, text="—", text_color=TXT, font=("Segoe UI", 12, "bold"), anchor="w"); self.live_name.pack(fill="x", padx=12)
        self.live_stage = ctk.CTkLabel(lv, text="Idle", text_color=MUT, font=("Segoe UI", 11), anchor="w"); self.live_stage.pack(fill="x", padx=12)
        self.live_stats = ctk.CTkLabel(lv, text="Batch 0/0  •  Speed --", text_color="#4ade80", font=("Consolas", 11), anchor="w"); self.live_stats.pack(fill="x", padx=12)
        ctk.CTkButton(lv, text="🔍 Open big preview (double-click row)", height=26, fg_color=CARD2, hover_color=ACC, command=self.open_preview).pack(fill="x", padx=10, pady=(4, 8))

    def build_pages(self, m):
        self.pages = {}
        host = ctk.CTkFrame(m, fg_color="transparent"); host.grid(row=1, column=0, sticky="nsew")
        host.grid_columnconfigure(0, weight=1); host.grid_rowconfigure(0, weight=1)
        for key, fn in (("enhance", self.page_enhance), ("auto", self.page_auto), ("meta", self.page_meta), ("tools", self.page_tools),
                        ("mute", self.page_mute), ("adobe", self.page_adobe), ("about", self.page_about), ("remotion", lambda f: remo.page(self, f)), ("reels", lambda f: remo.reel_page(self, f)), ("events", lambda f: events.page(self, f))):
            f = ctk.CTkScrollableFrame(host, fg_color="transparent", corner_radius=0)
            f.grid(row=0, column=0, sticky="nsew"); fn(f); self.pages[key] = f

    def build_controls(self, m):
        c = self.card(m); c.grid(row=2, column=0, sticky="ew", pady=(6, 0))
        r1 = ctk.CTkFrame(c, fg_color="transparent"); r1.pack(fill="x", padx=10, pady=(8, 2))
        ctk.CTkLabel(r1, text="Output:", text_color=GOLD, font=("Segoe UI", 12, "bold")).pack(side="left")
        default = str(Path("C:/HAMZA_ENHANCER_OUTPUT") if sys.platform == "win32" else Path.home() / "Hamza_Enhancer_Output")
        self.dest = self.var("dest", default)
        ctk.CTkEntry(r1, textvariable=self.dest, height=28).pack(side="left", fill="x", expand=True, padx=8)
        self.space = ctk.CTkLabel(r1, text="", text_color="#4ade80", width=110); self.space.pack(side="left")
        ctk.CTkButton(r1, text="Browse", width=70, height=28, fg_color=CARD2, command=lambda: self.pick_dir(self.dest)).pack(side="left", padx=3)
        ctk.CTkButton(r1, text="Open", width=60, height=28, fg_color=CARD2, command=self.open_out).pack(side="left")
        self.dest.trace_add("write", lambda *a: self.update_space()); self.update_space()
        r2 = ctk.CTkFrame(c, fg_color="transparent"); r2.pack(fill="x", padx=10, pady=(4, 4))
        self.start_btn = ctk.CTkButton(r2, text="▶  START", width=200, height=46, font=("Segoe UI", 15, "bold"), fg_color=GREEN, hover_color="#13c48c", command=self.on_start)
        self.start_btn.pack(side="left")
        ctk.CTkButton(r2, text="■ STOP", width=90, height=46, font=("Segoe UI", 13, "bold"), fg_color=RED, hover_color="#f2607f", command=self.stop).pack(side="left", padx=8)
        mid = ctk.CTkFrame(r2, fg_color="transparent"); mid.pack(side="left", fill="x", expand=True, padx=6)
        tp = ctk.CTkFrame(mid, fg_color="transparent"); tp.pack(fill="x")
        self.pct = ctk.CTkLabel(tp, text="0%", font=("Segoe UI", 22, "bold"), text_color="white", width=70, anchor="w"); self.pct.pack(side="left")
        self.stats = ctk.CTkLabel(tp, text="Idle", text_color=MUT, font=("Segoe UI", 12), anchor="w"); self.stats.pack(side="left", padx=6)
        self.pbar = ctk.CTkProgressBar(mid, height=14, progress_color=ACC, fg_color=CARD2); self.pbar.pack(fill="x", pady=(2, 0)); self.pbar.set(0)
        self.logbox = ctk.CTkTextbox(c, height=64, fg_color="#0d0b14", text_color="#c8b6ff", font=("Consolas", 11), state="disabled")
        self.logbox.pack(fill="x", padx=10, pady=(2, 10))

    # ------------------------------------------------------------ pages
    def page_enhance(self, f):
        f.grid_columnconfigure((0, 1), weight=1, uniform="a")
        L = self.card(f, "Engine & Resolution"); L.grid(row=0, column=0, sticky="nsew", padx=(0, 5), pady=2)
        self.eng_var = tk.StringVar(value=self.cfg.get("engine_label", "Real-ESRGAN AI")); self.vars["engine_label"] = self.eng_var
        self.seg(L, list(ENGINES), self.eng_var).pack(fill="x", padx=12, pady=3)
        self.speed = self.var("speed", "Turbo")
        self.seg(L, list(core.SPEED), self.speed, command=lambda v: self.hint.configure(text=SPEED_HINT[v])).pack(fill="x", padx=12, pady=3)
        self.hint = ctk.CTkLabel(L, text=SPEED_HINT[self.speed.get()], text_color=MUT, font=("Segoe UI", 11), wraplength=470, justify="left"); self.hint.pack(anchor="w", padx=12)
        ctk.CTkLabel(L, text="Target resolution (ek ya zyada - AI pass ek hi baar chalta hai):", text_color=TXT, font=("Segoe UI", 12)).pack(anchor="w", padx=12, pady=(8, 2))
        row = ctk.CTkFrame(L, fg_color="transparent"); row.pack(fill="x", padx=12, pady=(0, 10)); self.res_vars = {}
        for k, label, H, _ in core.RESOLUTIONS:
            v = self.var(f"res_{k}", k == "4k"); self.res_vars[k] = v
            ctk.CTkCheckBox(row, text=label, variable=v, width=20, checkbox_width=20, checkbox_height=20, fg_color=ACC).pack(side="left", padx=(0, 10))
        ctk.CTkButton(row, text="All", width=40, height=24, fg_color=CARD2, command=lambda: [v.set(True) for v in self.res_vars.values()]).pack(side="left")
        R = self.card(f, "Output Options"); R.grid(row=0, column=1, sticky="nsew", padx=(5, 0), pady=2)
        sw = ctk.CTkFrame(R, fg_color="transparent"); sw.pack(fill="x", padx=12)
        for i, (k, t, d) in enumerate((("vip", "VIP Detail + Color boost", True), ("mute", "Mute video audio", False), ("adobe", "Adobe safe JPEG (≤45 MB)", False),
                                       ("hw", "GPU video encoder (auto)", True), ("skip", "Skip already processed", True))):
            ctk.CTkSwitch(sw, text=t, variable=self.var(k, d), progress_color=ACC, font=("Segoe UI", 12)).grid(row=i // 2, column=i % 2, sticky="w", padx=(0, 14), pady=3)
        g = ctk.CTkFrame(R, fg_color="transparent"); g.pack(fill="x", padx=12, pady=(4, 10))
        for i, (lab, widget) in enumerate((
                ("Naming", lambda p: ctk.CTkOptionMenu(p, values=NAMING, variable=self.var("naming", NAMING[0]), fg_color=CARD2, button_color=ACC, dynamic_resizing=False, width=300)),
                ("Codec", lambda p: self.seg(p, ["H.264 (compatible)", "H.265 (small, 8K)"], self.var("codec_l", "H.264 (compatible)"))),
                ("FPS", lambda p: self.seg(p, ["Original", "30", "60"], self.var("fps", "Original"))),
                ("Quality", lambda p: ctk.CTkOptionMenu(p, values=QUALITY, variable=self.var("quality", QUALITY[1]), fg_color=CARD2, button_color=ACC, dynamic_resizing=False, width=300)))):
            ctk.CTkLabel(g, text=lab, text_color=MUT, width=60, anchor="w").grid(row=i, column=0, pady=3); widget(g).grid(row=i, column=1, sticky="w", pady=3)

    def page_auto(self, f):
        c = self.card(f, "🚀 Full Auto - ek click mein poora stock workflow"); c.pack(fill="x", pady=2)
        ctk.CTkLabel(c, text="Queue ki files par ye steps ek ke baad ek chalte hain. Har step ki settings uske apne page se aati hain (AI Enhance / Metadata).\n"
                             "Metadata step enhanced (sabse badi resolution wali) files par chalta hai, aur CSV + embed bhi un hi files ka banta hai.",
                     text_color=MUT, justify="left").pack(anchor="w", padx=12)
        r = ctk.CTkFrame(c, fg_color="transparent"); r.pack(anchor="w", padx=12, pady=10)
        for k, t, d in (("a_enh", "1. AI Enhance", True), ("a_meta", "2. Title + Keywords + CSV (+ embed)", True), ("a_chk", "3. Stock Check", True)):
            ctk.CTkCheckBox(r, text=t, variable=self.var(k, d), fg_color=ACC).pack(side="left", padx=(0, 22))

    def page_meta(self, f):
        f.grid_columnconfigure((0, 1, 2, 3), weight=1, uniform="p")
        self.prov = {}
        for i, (name, (label, _fn, dmodel, models, _gap)) in enumerate(meta.PROVIDERS.items()):
            c = self.card(f); c.grid(row=0, column=i, sticky="nsew", padx=3, pady=2)
            top = ctk.CTkFrame(c, fg_color="transparent"); top.pack(fill="x", padx=8, pady=(8, 2))
            en = self.var(f"en_{name}", name in ("gemini", "groq"))
            ctk.CTkSwitch(top, text="", variable=en, width=40, progress_color=GREEN).pack(side="left")
            ctk.CTkLabel(top, text=label, text_color=GOLD, font=("Segoe UI", 12, "bold")).pack(side="left")
            model = self.var(f"model_{name}", dmodel)
            ctk.CTkComboBox(c, values=models, variable=model, height=26, fg_color=CARD2, button_color=ACC, font=("Segoe UI", 11)).pack(fill="x", padx=8, pady=2)
            ctk.CTkLabel(c, text="API keys (ek line = ek key):", text_color=MUT, font=("Segoe UI", 10)).pack(anchor="w", padx=10)
            t = ctk.CTkTextbox(c, height=46, fg_color="#0d0b14", font=("Consolas", 10)); t.pack(fill="x", padx=8, pady=(0, 8))
            t.insert("1.0", self.cfg.get(f"keys_{name}", ""))
            self.prov[name] = {"enabled": en, "model": model, "keys": t}
        o = self.card(f); o.grid(row=1, column=0, columnspan=4, sticky="ew", padx=3, pady=4)
        ctk.CTkLabel(o, text="Sites (ek AI call se har site ka alag CSV banta hai - title/keyword limit har site ki apni):", text_color=GOLD, font=("Segoe UI", 12, "bold")).pack(anchor="w", padx=12, pady=(8, 2))
        pr = ctk.CTkFrame(o, fg_color="transparent"); pr.pack(fill="x", padx=12)
        for i, (name, p) in enumerate(meta.PLATFORMS.items()):
            ctk.CTkCheckBox(pr, text=name + ("" if p["verified"] else " *"), variable=self.var(f"pf_{name}", name in ("Adobe Stock", "Shutterstock")), width=20, checkbox_width=18,
                            checkbox_height=18, fg_color=ACC, font=("Segoe UI", 12)).grid(row=i // 5, column=i % 5, sticky="w", padx=(0, 18), pady=2)
        r = ctk.CTkFrame(o, fg_color="transparent"); r.pack(fill="x", padx=12, pady=(6, 2))
        ctk.CTkLabel(r, text="Title max", text_color=MUT).pack(side="left"); ctk.CTkEntry(r, textvariable=self.var("m_title", "120"), width=50, height=28).pack(side="left", padx=(4, 12))
        ctk.CTkLabel(r, text="Context hint", text_color=MUT).pack(side="left")
        ctk.CTkEntry(r, textvariable=self.var("m_ctx", ""), placeholder_text="optional: e.g. Dubai skyline, drone shot", height=28).pack(side="left", fill="x", expand=True, padx=(4, 12))
        ctk.CTkSwitch(r, text="AI-generated (Prompt/Model)", variable=self.var("m_ai", False), progress_color=ACC).pack(side="left", padx=(0, 6))
        ctk.CTkEntry(r, textvariable=self.var("m_model", "Midjourney"), width=110, height=28).pack(side="left")
        r2 = ctk.CTkFrame(o, fg_color="transparent"); r2.pack(fill="x", padx=12, pady=(2, 8))
        ctk.CTkLabel(r2, text="Source", text_color=MUT).pack(side="left")
        self.seg(r2, ["Queue", "Folder"], self.var("m_src", "Queue")).pack(side="left", padx=(6, 4))
        ctk.CTkEntry(r2, textvariable=self.var("m_folder", ""), placeholder_text="folder (enhanced output)", height=28).pack(side="left", fill="x", expand=True, padx=4)
        ctk.CTkButton(r2, text="...", width=30, height=28, fg_color=CARD2, command=lambda: self.pick_dir(self.vars["m_folder"])).pack(side="left")
        ctk.CTkSwitch(r2, text="Embed IPTC/XMP in JPG/video copies", variable=self.var("m_embed", True), progress_color=ACC).pack(side="left", padx=12)
        ctk.CTkButton(r2, text="View / Edit Results", width=140, height=28, fg_color=CARD2, command=self.show_results).pack(side="left")
        ctk.CTkLabel(o, text="* in sites ka column-format aam layout hai (verify nahi) - reject ho to hamza_meta.py ke PLATFORMS mein badlein. Brand names khud filter hote hain.",
                     text_color=MUT, font=("Segoe UI", 10)).pack(anchor="w", padx=12, pady=(0, 8))

    def page_tools(self, f):
        c = self.card(f, "Toolbox (queue ki files par)"); c.pack(fill="x", pady=2)
        self.tool = self.var("tool", TOOLS[0])
        self.seg(c, TOOLS, self.tool, command=lambda v: self.show_tool(v)).pack(fill="x", padx=12, pady=4)
        self.tool_frames = {}
        host = ctk.CTkFrame(c, fg_color="transparent"); host.pack(fill="x", padx=12, pady=(2, 10))

        def panel(name, build):
            fr = ctk.CTkFrame(host, fg_color="transparent"); build(fr); self.tool_frames[name] = fr

        def row(fr, items):
            for t, w in items:
                ctk.CTkLabel(fr, text=t[0], text_color=MUT).pack(side="left", padx=(0, 4)); w(fr).pack(side="left", padx=(0, 16))
        ent = lambda key, d, wd=60: (lambda p: ctk.CTkEntry(p, textvariable=self.var(key, str(d)), width=wd, height=28))
        panel("Image Convert", lambda fr: (row(fr, [("Format", lambda p: self.seg(p, ["JPG", "PNG", "WEBP"], self.var("t_fmt", "JPG"))), ("Max side px (0=keep)", ent("t_max", 0, 70)),
                                                    ("Quality", ent("t_q", 92)), ("Target MB (0=off)", ent("t_mb", 0))]),
                                           ctk.CTkSwitch(fr, text="Strip metadata + sRGB", variable=self.var("t_strip", True), progress_color=ACC).pack(side="left")))
        panel("Video Compress", lambda fr: row(fr, [("Height", lambda p: ctk.CTkOptionMenu(p, values=["Original", "1080", "720", "480"], variable=self.var("t_vh", "1080"), fg_color=CARD2, button_color=ACC, width=100)),
                                                    ("CRF (low=better)", ent("t_crf", 23)), ("Mute", lambda p: ctk.CTkSwitch(p, text="", variable=self.var("t_vmute", False), progress_color=ACC, width=40))]))
        panel("Video Split", lambda fr: (row(fr, [("Max seconds per clip", ent("t_seg", 30))]),
                                         ctk.CTkSwitch(fr, text="Exact cuts (re-encode, slower)", variable=self.var("t_exact", False), progress_color=ACC).pack(side="left")))
        panel("Frames", lambda fr: row(fr, [("Frames per video", ent("t_frames", 3))]))
        panel("Duplicates", lambda fr: row(fr, [("Similarity (0 = exact copy, 6 = near-duplicate, 12 = loose)", ent("t_dup", 6))]))
        panel("Strip Metadata", lambda fr: ctk.CTkLabel(fr, text="EXIF/GPS/camera info hata kar clean copy banata hai (images re-save, videos copy).", text_color=MUT).pack(side="left"))
        self.tool_desc = ctk.CTkLabel(c, text="", text_color=MUT, font=("Segoe UI", 11)); self.tool_desc.pack(anchor="w", padx=12, pady=(0, 8))
        self.show_tool(self.tool.get())

    TOOL_DESC = {"Image Convert": "Output: <Output>/Converted. Adobe ke liye JPG + Target MB se file size control.",
                 "Video Compress": "Output: <Output>/Compressed. GPU encoder khud use hota hai.",
                 "Video Split": "Output: <Output>/Split. Adobe Stock clips 5-60 sec - lambi video ko tukron mein kaatein (copy mode = bohat fast).",
                 "Frames": "Output: <Output>/Frames. Videos se preview/thumbnail JPG nikalta hai.",
                 "Duplicates": "Queue mein milti-julti images/videos dhoondta hai (reject hone se bachne ke liye). Files delete nahi karta, sirf dikhata hai.",
                 "Strip Metadata": "Output: <Output>/Clean."}

    def show_tool(self, v):
        for k, fr in self.tool_frames.items():
            fr.pack(anchor="w") if k == v else fr.pack_forget()
        self.tool_desc.configure(text=self.TOOL_DESC.get(v, ""))

    def page_mute(self, f):
        c = self.card(f, "Mute & Rename (original files change nahi hoti)"); c.pack(fill="x", pady=2)
        ctk.CTkLabel(c, text="Queue ki videos se sirf awaaz hatata hai aur rename karta hai. Video COPY hoti hai (quality same, bohat fast).\nImages sirf rename hoke copy hoti hain. Output: <Output folder>/Muted_Renamed",
                     text_color=MUT, justify="left").pack(anchor="w", padx=12)
        r = ctk.CTkFrame(c, fg_color="transparent"); r.pack(anchor="w", padx=12, pady=10)
        ctk.CTkLabel(r, text="Video prefix").pack(side="left"); ctk.CTkEntry(r, textvariable=self.var("m_vp", "Video_"), width=110).pack(side="left", padx=(6, 18))
        ctk.CTkLabel(r, text="Image prefix").pack(side="left"); ctk.CTkEntry(r, textvariable=self.var("m_ip", "Image_"), width=110).pack(side="left", padx=6)

    def page_adobe(self, f):
        c = self.card(f, "Stock Check (upload se pehle)"); c.pack(fill="x", pady=2)
        ctk.CTkLabel(c, text="Queue ki har file check hoti hai aur Progress column mein ✓ / ✗ reason aata hai:\n"
                             "•  Images: JPEG, kam az kam 4 MP, 45 MB se chhoti, 100 MP se kam\n"
                             "•  Videos: kam az kam 1280x720, clip 5-60 second\n"
                             "Ye Adobe Stock ke rules mere ilm ke mutabiq hain - upload se pehle official contributor guidelines ek baar zaroor dekh lein.",
                     text_color=MUT, justify="left").pack(anchor="w", padx=12, pady=(0, 10))

    def page_about(self, f):
        c = self.card(f, f"Hamza Enhancer v{core.APP_VERSION}"); c.pack(fill="x", pady=2)
        appdir = MAIN_FILE.parent
        ctk.CTkLabel(c, text=f"App folder:  {appdir}\n\nUpdate ka tareeqa: naye .py files is 'app' folder mein copy-replace kar dein aur software dobara kholein.\n"
                             "Dobara kuch install ya build karne ki zaroorat nahi (ffmpeg, AI engine aur settings wahin rehti hain).",
                     text_color=MUT, justify="left", wraplength=800).pack(anchor="w", padx=12, pady=(0, 6))
        ctk.CTkButton(c, text="Open app folder", width=150, fg_color=CARD2, command=lambda: self.open_path(appdir)).pack(anchor="w", padx=12, pady=(0, 10))

    def show_page(self, key):
        self.page = key
        for k, p in self.pages.items():
            p.grid() if k == key else p.grid_remove()
        for k, b in self.nav.items(): b.configure(fg_color=ACC if k == key else "transparent")
        self.start_btn.configure(text={"enhance": "▶  START ENHANCE", "auto": "🚀  RUN FULL AUTO", "meta": "▶  GENERATE", "tools": "▶  RUN TOOL",
                                       "mute": "▶  MUTE + RENAME", "adobe": "▶  CHECK FILES", "about": "▶  START", "remotion": "🎬  MAKE VIDEOS", "reels": "📱  MAKE REELS", "events": "📅  RUN"}[key])

    # ------------------------------------------------------------ queue ops
    def pick_dir(self, var):
        d = filedialog.askdirectory()
        if d: var.set(d)

    def import_files(self):
        self.add_paths(filedialog.askopenfilenames(filetypes=[("Media", " ".join("*" + e for e in sorted(core.VIDEO_EXT | core.IMAGE_EXT))), ("All", "*.*")]))

    def import_folder(self):
        d = filedialog.askdirectory()
        if d: self.add_paths([d])

    def add_paths(self, paths):
        have = {str(it["path"]) for it in self.items}; new = []
        for p in map(Path, paths):
            for x in (sorted(p.rglob("*")) if p.is_dir() else [p]):
                if x.is_file() and core.kind_of(x) and str(x) not in have and ".hamza_tmp" not in x.parts:
                    iid = self.tree.insert("", "end", text="  " + x.name, values=("Video" if core.kind_of(x) == "v" else "Image", "...", core.human(x.stat().st_size), "Waiting"))
                    it = {"path": x, "iid": iid, "kind": core.kind_of(x), "outs": {}}; self.items.append(it); have.add(str(x)); new.append(it)
        self.qcount.configure(text=f"{len(self.items)} files"); self.log(f"{len(new)} file(s) add hui.")
        if new: threading.Thread(target=self.fill_info, args=(new,), daemon=True).start()

    def fill_info(self, new):
        def one(it):
            try: th = core.make_thumb(it["path"])
            except Exception: th = None
            return core.media_info(it["path"]), th
        with ThreadPoolExecutor(3) as ex:
            for it, (r, th) in zip(new, ex.map(one, new)):
                self.ui(self.set_info, it, r, th)

    def set_info(self, it, r, th):
        if not self.tree.exists(it["iid"]): return
        self.tree.set(it["iid"], "res", r)
        if th is not None:
            ph = ImageTk.PhotoImage(th); self.thumbs[it["iid"]] = ph; self.tree.item(it["iid"], image=ph)

    def remove_sel(self):
        if self.running: return
        sel = set(self.tree.selection())
        self.items = [i for i in self.items if i["iid"] not in sel]
        for s in sel: self.tree.delete(s)
        self.qcount.configure(text=f"{len(self.items)} files")

    def clear_queue(self):
        if self.running: return
        self.tree.delete(*self.tree.get_children()); self.items.clear(); self.thumbs.clear(); self.qcount.configure(text="0 files")
        self.cmp.set_images(None)

    def item_status(self, it, frac, text):
        def w():
            if not self.tree.exists(it["iid"]): return
            t = text or ""
            fail = t.startswith("FAILED") or t.startswith("✗")
            done = frac >= 1 and not fail
            shown = ("✗ " + t.replace("FAILED:", "").lstrip("✗ ").strip()) if fail else (f"✓ {t}" if done else f"{bar(frac)} {frac * 100:3.0f}%  {t}")
            self.tree.set(it["iid"], "status", shown)
            self.tree.item(it["iid"], tags=("fail",) if fail else ("done",) if done else ())
            if not done and not fail:
                self.live_name.configure(text=it["path"].name if hasattr(it["path"], "name") else str(it["path"]))
                self.live_stage.configure(text=f"{frac * 100:.0f}%  {t}")
            elif done:
                self.live_stage.configure(text=f"✓ {t}"[:48])
        self.ui(w)

    def update_space(self):
        try:
            p = Path(self.dest.get()); p = p if p.exists() else next((x for x in p.parents if x.exists()), Path.home())
            self.space.configure(text=f"{shutil.disk_usage(p).free / 1024 ** 3:.0f} GB free")
        except Exception: self.space.configure(text="")

    def open_path(self, p):
        try:
            if sys.platform == "win32": os.startfile(p)
            else: subprocess.Popen(["xdg-open", str(p)])
        except Exception: pass

    def open_out(self):
        p = Path(self.dest.get()); p.mkdir(parents=True, exist_ok=True); self.open_path(p)

    def detect_gpu(self):
        self.ui(lambda: self.gpu_lbl.configure(text="detecting...", text_color=MUT))
        g = core.detect_gpu(); self.gpu = g
        if not g:
            self.ui(lambda: self.gpu_lbl.configure(text="Vulkan GPU nahi mila.\n'Fast Sharpen' engine use karein.", text_color=RED))
            self.log("WARNING: Vulkan GPU detect nahi hua - AI engine nahi chalega. Graphics driver update karein ya 'Fast Sharpen' use karein.")
        elif g["soft"]:
            self.ui(lambda: self.gpu_lbl.configure(text=f"{g['name']}\n(CPU mode - bohat slow)", text_color=GOLD))
            self.log("WARNING: AI sirf CPU par chalega (bohat slow). Real GPU ka driver check karein.")
        else:
            self.ui(lambda: self.gpu_lbl.configure(text=f"{g['name']}\n(GPU {g['id']}) ✓", text_color="#4ade80"))
            self.log(f"GPU: {g['name']} (id {g['id']}) - AI is par chalega.")

    # ------------------------------------------------------------ live preview
    def best_out(self, it):
        outs = it.get("outs") or {}
        if not outs: return None
        order = [r[1] for r in core.RESOLUTIONS]
        return outs[max(outs, key=lambda k: order.index(k) if k in order else -1)]

    def on_select(self):
        sel = self.tree.selection()
        it = next((i for i in self.items if sel and i["iid"] == sel[0]), None)
        if it: self.show_live(it)

    def show_live(self, it, out=None):
        out = out or self.best_out(it)
        self.live_name.configure(text=it["path"].name)
        self._lt = getattr(self, "_lt", 0) + 1; tok = self._lt

        def work():
            try:
                b = core.load_preview(it["path"], 700); a = core.load_preview(out, 700) if out else None
                if tok == self._lt: self.ui(self.cmp.set_images, b, a)
            except Exception: pass
        threading.Thread(target=work, daemon=True).start()

    def on_output(self, it, label, path):
        if isinstance(it, dict): it.setdefault("outs", {})[label] = path
        if self.running and isinstance(it, dict) and "iid" in it: self.show_live(it, path)

    def open_preview(self):
        sel = self.tree.selection()
        it = next((i for i in self.items if sel and i["iid"] == sel[0]), None)
        if not it: return messagebox.showinfo("Preview", "Pehle queue mein koi file select karein.")
        if not it.get("outs"): return messagebox.showinfo("Preview", "Is file ka output abhi nahi bana. Pehle enhance chalayein.")
        win = ctk.CTkToplevel(self); win.title(f"Compare - {it['path'].name}"); win.geometry("1100x700"); win.configure(fg_color=BG); win.after(200, win.lift)
        top = ctk.CTkFrame(win, fg_color="transparent"); top.pack(fill="x", padx=10, pady=8)
        labels = list(it["outs"]); cur = tk.StringVar(value=labels[-1])
        cv = CompareView(win); cv.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        state = {"mode": "fit"}

        def load(*_):
            out = it["outs"][cur.get()]; mode = state["mode"]

            def work():
                try:
                    if mode == "100": b, a = core.load_preview(it["path"], 8000), core.load_preview(out, 9000)
                    else: b, a = core.load_preview(it["path"], 1600), core.load_preview(out, 1600)
                    if mode == "100" and core.kind_of(out) == "i":
                        from PIL import Image as _I
                        a = _I.open(out).convert("RGB"); b = _I.open(it["path"]).convert("RGB")
                    self.ui(lambda: (cv.set_mode(mode), cv.set_images(b, a)))
                except Exception as e: self.log(f"Preview error: {e}")
            threading.Thread(target=work, daemon=True).start()
        ctk.CTkLabel(top, text="Resolution:", text_color=MUT).pack(side="left")
        ctk.CTkOptionMenu(top, values=labels, variable=cur, command=load, fg_color=CARD2, button_color=ACC, width=140).pack(side="left", padx=8)
        mseg = tk.StringVar(value="Fit")
        self.seg(top, ["Fit", "100% zoom"], mseg, command=lambda v: (state.update(mode="100" if v != "Fit" else "fit"), load())).pack(side="left", padx=8)
        ctk.CTkLabel(top, text="Divider ko drag karein: Before ←→ After", text_color=MUT).pack(side="left", padx=10)
        load()

    # ------------------------------------------------------------ run control
    def on_start(self):
        fn = {"enhance": self.job_enhance, "auto": self.job_auto, "meta": self.job_meta, "tools": self.job_tools, "mute": self.job_mute,
              "adobe": self.job_adobe, "about": None, "remotion": lambda: remo.job(self), "reels": lambda: remo.reel_job(self), "events": lambda: events.job(self)}[self.page]
        if fn is None: return
        if self.running: return messagebox.showinfo("Busy", "Pehla kaam chal raha hai. STOP dabayein ya intezar karein.")
        if self.page not in ("remotion", "reels", "events") and not (self.page == "meta" and self.vars["m_src"].get() == "Folder") and not self.items:
            return messagebox.showwarning("Queue khali", "Pehle files import karein.")
        uses_ai = (self.page == "enhance" or (self.page == "auto" and self.vars["a_enh"].get())) and ENGINES.get(self.eng_var.get()) == "esrgan"
        if uses_ai:
            if not core.find_esrgan(): return messagebox.showerror("Engine", "Real-ESRGAN engine nahi mila. 'Fast Sharpen' use karein.")
            if (not self.gpu or self.gpu["soft"]) and not messagebox.askyesno("GPU nahi mila", "Real GPU detect nahi hua - AI bohat slow chalega (ghanton). Phir bhi chalayein?\n\n(Behtar: 'Fast Sharpen' engine)"):
                return
        self.save_cfg(); Path(self.dest.get()).mkdir(parents=True, exist_ok=True)
        self.ctx = core.Ctx(self.log); self.running = True
        self.start_btn.configure(state="disabled"); self.set_overall(0, 0, None, "Starting...")
        if self.page in ("enhance", "auto", "mute", "tools"):
            for it in self.items: self.item_status(it, 0, "Waiting")
        threading.Thread(target=self.wrap, args=(fn,), daemon=True).start()

    def wrap(self, fn):
        t0 = time.time()
        try: fn(); self.log(f"=== Finished in {core.fmt_time(time.time() - t0)} ===")
        except core.Cancelled: self.log("Stopped.")
        except Exception as e: self.log(f"ERROR: {e}")
        finally:
            self.running = False
            self.ui(lambda: (self.start_btn.configure(state="normal"), self.update_space(), self.stats.configure(text=f"Finished  •  total time {core.fmt_time(time.time() - t0)}"), self.bell()))

    def stop(self):
        if self.running: self.log("Stop ho raha hai..."); self.ctx.kill()

    def set_overall(self, o, el, eta, text=None):
        job = self.cur_job

        def w():
            self.pbar.set(o); self.pct.configure(text=f"{o * 100:.0f}%")
            done = sum(1 for f in job.frac if f >= 1) if job else 0
            n = job.n if job else 0
            self.stats.configure(text=text or f"Files {done}/{n}  •  Elapsed {core.fmt_time(el)}  •  Remaining {core.fmt_time(eta) if eta is not None else '--:--:--'}")
            spd = f"{done / (el / 60):.1f} files/min" if el > 5 and done else "--"
            self.live_stats.configure(text=f"Batch {done}/{n}  •  Speed {spd}")
        self.ui(w)

    def make_job(self, items):
        j = core.Job(items, lambda i, f, t: self.item_status(items[i], f, t) if "iid" in items[i] else None, self.set_overall,
                     lambda i, label, p: self.on_output(items[i], label, p))
        self.cur_job = j
        return j

    # ------------------------------------------------------------ jobs
    def enhance_settings(self):
        V = self.vars; fps = V["fps"].get()
        return {"engine": ENGINES[self.eng_var.get()], "speed": V["speed"].get(), "vip": V["vip"].get(), "mute": V["mute"].get(), "adobe": V["adobe"].get(),
                "hw": V["hw"].get(), "skip": V["skip"].get(), "codec": "h265" if "265" in V["codec_l"].get() else "h264",
                "fps": 0 if fps == "Original" else int(fps), "crf": int(re.search(r"CRF (\d+)", V["quality"].get()).group(1)),
                "gpu": self.gpu["id"] if self.gpu else None}

    def job_enhance(self, items=None):
        V = self.vars; s = self.enhance_settings()
        mode = NAMING.index(V["naming"].get()) if V["naming"].get() in NAMING else 0
        ress = [r for r in core.RESOLUTIONS if self.res_vars[r[0]].get()]
        if not ress: return self.log("Koi resolution select nahi ki.")
        items = items or list(self.items)
        self.log(f"=== Enhance: {len(items)} files x {len(ress)} res | {self.eng_var.get()} | {s['speed']} ===")
        if s["hw"] and any(i["kind"] == "v" for i in items):
            hw = core.hw_encoder(s["codec"]); self.log(f"Video encoder: {'GPU (' + hw + ')' if hw else 'CPU'}")
        core.run_enhance(items, ress, s, Path(self.dest.get()), mode, self.make_job(items), self.ctx)
        self.log(f"Output: {self.dest.get()}")
        return items

    def job_auto(self):
        V = self.vars; items = list(self.items); new = items
        if V["a_enh"].get():
            self.log("--- Step 1: AI Enhance ---"); self.job_enhance(items)
            new = []
            for it in items:
                p = self.best_out(it)
                if p: new.append({"path": Path(p), "kind": core.kind_of(p), "outs": {}})
            if not new: return self.log("Enhance ke baad koi output nahi bana - rukk gaya.")
        if V["a_meta"].get():
            self.log("--- Step 2: Metadata ---"); self.job_meta(new)
        if V["a_chk"].get():
            self.log("--- Step 3: Stock Check ---"); self.job_adobe(new)

    def job_mute(self):
        dest = Path(self.dest.get()) / "Muted_Renamed"; items = list(self.items); job = self.make_job(items); cnt = {"v": 0, "i": 0}
        for n, it in enumerate(items):
            self.ctx.check(); k = it["kind"]; cnt[k] += 1
            name = f"{self.vars['m_vp' if k == 'v' else 'm_ip'].get()}{cnt[k]}" + (".mp4" if k == "v" else it["path"].suffix.lower())
            try:
                core.mute_rename(it["path"], dest / name, self.ctx); job.set(n, 1.0, f"-> {name}", force=True)
            except core.Cancelled: raise
            except Exception as e: job.set(n, 1.0, f"FAILED: {e}", force=True)
        self.log(f"Output: {dest}")

    def job_adobe(self, items=None):
        items = items or list(self.items); job = self.make_job(items); bad = 0

        def chk(n):
            try: ok, notes, extra = core.adobe_check(items[n]["path"])
            except Exception as e: return n, False, [str(e)], ""
            return n, ok, notes, extra
        with ThreadPoolExecutor(4) as ex:
            for n, ok, notes, extra in ex.map(chk, range(len(items))):
                self.ctx.check()
                job.set(n, 1.0, f"{extra}  OK for Adobe Stock" if ok else "✗ " + "; ".join(notes), force=True); bad += (not ok)
                if not ok: self.log(f"✗ {Path(items[n]['path']).name}: {'; '.join(notes)}")
        self.log(f"Stock check: {len(items) - bad} OK, {bad} masle wali files.")

    def job_tools(self):
        V = self.vars; tool = V["tool"].get(); items = list(self.items); dest = Path(self.dest.get()); job = self.make_job(items)
        num = lambda k, d: (lambda v: int(float(v)) if str(v).strip() else d)(V[k].get())
        if tool == "Duplicates":
            hashes, back = {}, {}
            for n, it in enumerate(items):
                self.ctx.check()
                try: hashes[n] = tools.dhash(it["path"])
                except Exception: pass
                job.set(n, 1.0, "hashed", force=True)
            groups = tools.group_duplicates(hashes, num("t_dup", 6))
            for g in groups:
                names = [items[n]["path"].name for n in g]
                self.log("DUPLICATE group: " + "  |  ".join(names))
                for n in g[1:]: job.set(n, 1.0, f"✗ duplicate of {names[0]}", force=True)
            return self.log(f"Duplicates: {len(groups)} group(s) mile." if groups else "Koi duplicate nahi mila ✓")
        sub = {"Image Convert": "Converted", "Video Compress": "Compressed", "Video Split": "Split", "Frames": "Frames", "Strip Metadata": "Clean"}[tool]
        out = dest / sub
        for n, it in enumerate(items):
            self.ctx.check(); p = it["path"]; k = it["kind"]
            try:
                if tool == "Image Convert":
                    if k != "i": job.set(n, 1.0, "skipped (video)", force=True); continue
                    r = tools.img_convert(p, out / p.name, V["t_fmt"].get(), num("t_max", 0), num("t_q", 92), num("t_mb", 0), V["t_strip"].get(), V["t_strip"].get())
                    job.set(n, 1.0, f"-> {r.name} ({core.human(r.stat().st_size)})", force=True)
                elif tool == "Video Compress":
                    if k != "v": job.set(n, 1.0, "skipped (image)", force=True); continue
                    H = None if V["t_vh"].get() == "Original" else int(V["t_vh"].get())
                    s = {"engine": "cas", "speed": "Turbo", "vip": False, "mute": V["t_vmute"].get(), "hw": True, "skip": False, "codec": "h264", "fps": 0, "crf": num("t_crf", 23)}
                    res = ("c", "Compress", H, "."); sub_job = core.Job([{"path": p, "kind": "v", "idx": 0, "seq": n + 1}], lambda i, f, t: job.set(n, f, t), None)
                    core.run_video({"path": p, "kind": "v", "idx": 0, "seq": n + 1}, [res], s, out, 1, sub_job, self.ctx, None)
                    job.set(n, 1.0, "Compressed", force=True)
                elif tool == "Video Split":
                    if k != "v": job.set(n, 1.0, "skipped (image)", force=True); continue
                    job.set(n, 0.3, "Splitting...", force=True)
                    r = tools.video_split(p, out, num("t_seg", 30), V["t_exact"].get(), self.ctx); job.set(n, 1.0, f"{len(r)} clip(s)", force=True)
                elif tool == "Frames":
                    if k != "v": job.set(n, 1.0, "skipped (image)", force=True); continue
                    r = tools.extract_frames(p, out, num("t_frames", 3)); job.set(n, 1.0, f"{len(r)} frame(s)", force=True)
                elif tool == "Strip Metadata":
                    tools.strip_meta(p, out / p.name, self.ctx); job.set(n, 1.0, "clean copy saved", force=True)
            except core.Cancelled: raise
            except Exception as e: job.set(n, 1.0, f"FAILED: {str(e)[:70]}", force=True)
        self.log(f"Output: {out}")

    def job_meta(self, items=None):
        V = self.vars; provs = []
        for name, p in self.prov.items():
            keys = [k.strip() for k in p["keys"].get("1.0", "end").splitlines() if k.strip()]
            if p["enabled"].get() and keys: provs.append({"name": name, "model": p["model"].get().strip(), "keys": keys})
        if not provs: return self.log("Kam az kam ek provider ON karein aur uski API key daalein.")
        plats = [n for n in meta.PLATFORMS if V[f"pf_{n}"].get()]
        if not plats: return self.log("Kam az kam ek site (Adobe Stock, Shutterstock...) select karein.")
        if items is None:
            if V["m_src"].get() == "Folder":
                fd = Path(V["m_folder"].get() or self.dest.get())
                items = [{"path": x, "kind": core.kind_of(x)} for x in sorted(fd.rglob("*")) if x.is_file() and core.kind_of(x) and ".hamza_tmp" not in x.parts]
            else: items = list(self.items)
        if not items: return self.log("Is source mein koi media file nahi.")
        try: cap = int(V["m_title"].get())
        except Exception: return self.log("Title max mein number daalein.")
        opts = {"context": V["m_ctx"].get().strip(), "ai": V["m_ai"].get()}
        eng = meta.MetaEngine(provs, self.ctx); dest = Path(self.dest.get()); mdir = dest / "Metadata"; mdir.mkdir(parents=True, exist_ok=True)
        cache_p = mdir / "metadata_cache.json"; lock = threading.Lock()
        try: cache = json.loads(cache_p.read_text(encoding="utf-8"))
        except Exception: cache = {}
        job = self.make_job(items); rows = {}; state = {"exhausted": False}
        workers = max(1, min(eng.alive(), 12))
        self.log(f"=== Metadata: {len(items)} files | {eng.alive()} key(s) parallel | sites: {', '.join(plats)} ===")

        def work(n):
            it = items[n]; path = Path(it["path"]); ck = f"{path}|{path.stat().st_size}|v4|{opts['context']}|{opts['ai']}"
            if state["exhausted"]: return
            try:
                self.ctx.check()
                if ck in cache: m, tag = cache[ck], "cached"
                else:
                    job.set(n, 0.1, "Reading preview")
                    jpg = meta.get_preview_jpg(path, it["kind"]); job.set(n, 0.3, "AI writing title + keywords")
                    m, tag = eng.generate(jpg, it["kind"], opts)
                    with lock: cache[ck] = m
                rows[n] = (path, m)
                job.set(n, 1.0, f"{m['title_short'][:60]}  [{tag}]", force=True); self.log(f"{path.name}: {m['title_short']}  ({len(m['keywords'])} kw)")
            except core.AllExhausted:
                state["exhausted"] = True; job.set(n, 0.0, "Waiting (keys khatam)", force=True)
            except core.Cancelled: raise
            except Exception as e: job.set(n, 1.0, f"FAILED: {str(e)[:70]}", force=True)
        try:
            with ThreadPoolExecutor(workers) as ex: list(ex.map(work, range(len(items))))
        finally:
            try: cache_p.write_text(json.dumps(cache), encoding="utf-8")
            except Exception: pass
            self.meta_rows = [(rows[k][0], rows[k][1]) for k in sorted(rows)]
            if self.meta_rows:
                self.export_csvs(plats, cap, mdir)
                if V["m_embed"].get(): self.embed_all(dest / "Embedded")
        if state["exhausted"]: self.log("STOP: saari keys limit par hain. Ab tak ka kaam save hai - nayi key daalein ya kal dobara chalayein (resume hoga).")

    def export_csvs(self, plats, cap, mdir):
        model = self.vars["m_model"].get() if self.vars["m_ai"].get() else ""
        for pn in plats:
            data = []
            for path, m in self.meta_rows:
                mm = dict(m); mm["_cap"], mm["_model"] = cap, model; data.append((path.name, mm))
            out = mdir / f"metadata_{pn.replace(' / ', '_').replace(' ', '_')}.csv"
            meta.write_platform_csv(out, pn, data)
            self.log(f"CSV [{pn}]: {out}  ({len(data)} files)")

    def embed_all(self, edir):
        n = 0
        for path, m in self.meta_rows:
            try: meta.embed_file(path, edir / path.name, m, self.ctx); n += 1
            except Exception as e: self.log(f"Embed skip {path.name}: {e}")
        self.log(f"IPTC/XMP embedded: {n} file(s) -> {edir}")

    # ------------------------------------------------------------ results editor
    def show_results(self):
        if not self.meta_rows: return messagebox.showinfo("Results", "Abhi koi result nahi. Pehle GENERATE chalayein.")
        win = ctk.CTkToplevel(self); win.title("Metadata Results (double-click = edit)"); win.geometry("1100x560"); win.configure(fg_color=BG); win.after(200, win.lift)
        plats = [n for n in meta.PLATFORMS if self.vars[f"pf_{n}"].get()] or ["Generic"]
        cur = tk.StringVar(value=plats[0]); top = ctk.CTkFrame(win, fg_color="transparent"); top.pack(fill="x", padx=10, pady=8)
        tv = ttk.Treeview(win, columns=("t", "k", "c"), show="tree headings")
        tv.heading("#0", text="File"); tv.column("#0", width=200)
        for c, t, w in (("t", "Title (is site ke liye)", 560), ("k", "Keywords", 80), ("c", "Category", 150)): tv.heading(c, text=t); tv.column(c, width=w)
        tv.pack(fill="both", expand=True, padx=10, pady=(0, 6))

        def refresh(*_):
            tv.delete(*tv.get_children()); name = cur.get()
            for i, (path, m) in enumerate(self.meta_rows):
                row = meta.platform_row(name, m, path.name, int(self.vars["m_title"].get() or 200))
                tv.insert("", "end", iid=str(i), text=path.name, values=(m["title_long"] if len(m["title_long"]) <= min(meta.PLATFORMS[name]["title_max"], int(self.vars["m_title"].get() or 200)) else m["title_short"],
                                                                       min(len(m["keywords"]), meta.PLATFORMS[name]["kw_max"]), m.get("adobe_cat") or m.get("shutter_cats") or ""))

        def edit(_):
            sel = tv.selection()
            if not sel: return
            path, m = self.meta_rows[int(sel[0])]; d = ctk.CTkToplevel(win); d.title(path.name); d.geometry("700x470"); d.after(200, d.lift)
            for lab, key in (("Short title", "title_short"), ("Long title", "title_long")):
                ctk.CTkLabel(d, text=lab, text_color=MUT).pack(anchor="w", padx=12, pady=(8, 0)); e = ctk.CTkEntry(d); e.insert(0, m[key]); e.pack(fill="x", padx=12); d.__dict__[key] = e
            ctk.CTkLabel(d, text="Keywords (comma separated)", text_color=MUT).pack(anchor="w", padx=12, pady=(8, 0))
            kb = ctk.CTkTextbox(d, height=220); kb.insert("1.0", ", ".join(m["keywords"])); kb.pack(fill="both", expand=True, padx=12, pady=4)

            def save():
                m["title_short"], m["title_long"] = d.title_short.get().strip(), d.title_long.get().strip()
                m["keywords"] = [k.strip() for k in kb.get("1.0", "end").replace("\n", ",").split(",") if k.strip()]; refresh(); d.destroy()
            ctk.CTkButton(d, text="Save", command=save, fg_color=GREEN).pack(pady=8)
        tv.bind("<Double-1>", edit)
        ctk.CTkLabel(top, text="Site:", text_color=MUT).pack(side="left")
        ctk.CTkOptionMenu(top, values=plats, variable=cur, command=refresh, fg_color=CARD2, button_color=ACC).pack(side="left", padx=8)

        def export():
            mdir = Path(self.dest.get()) / "Metadata"; mdir.mkdir(parents=True, exist_ok=True)
            self.export_csvs(plats, int(self.vars["m_title"].get() or 200), mdir); messagebox.showinfo("Saved", str(mdir), parent=win)
        ctk.CTkButton(top, text="Export CSV (saari selected sites)", command=export, fg_color=ACC).pack(side="right")
        refresh()


if __name__ == "__main__":
    App().mainloop()
