"""Remotion Studio tab: prompts (xlsx/csv/txt/pdf) or auto ideas -> stock videos + Adobe/Shutterstock CSV."""
import urllib.request, urllib.error, traceback, base64, csv, json, os, random, re, shutil, subprocess, sys, time, zipfile
from pathlib import Path
from tkinter import filedialog
import customtkinter as ctk
import hamza_meta as meta

PROJ = Path(__file__).resolve().parent / "remotion"
NOWIN = 0x08000000 if sys.platform == "win32" else 0
THEMES = "blue purple gold green red teal white cream mint black orange pink".split()
BACKS = "solid gradient grid dots corner".split()
NEW = {'steps': 'steps step', 'hexsteps': 'hexsteps', 'gears': 'gear cog', 'arrows': 'arrow process', 'checklist': 'checklist tick', 'journey': 'journey road pin', 'ticker': 'ticker board', 'reticle': 'reticle target crosshair', 'glitch': 'glitch', 'matrix': 'matrix code rain', 'skyline': 'skyline city', 'hourglass': 'hourglass', 'equalizer': 'equalizer audio', 'topo': 'contour topographic', 'chat': 'chat message', 'appui': 'app ui software', 'logo': 'logo reveal', 'promo': 'sale offer discount promo', 'confetti': 'confetti celebration party', 'countdown': 'countdown timer', 'lowerthird': 'lower third', 'spiral': 'spiral galaxy', 'tunnel': 'tunnel warp vortex', 'terrain': 'terrain landscape mountain', 'sphere3d': 'sphere 3d orb', 'candlestick': 'candlestick candle forex crypto trading ohlc', 'multiline': 'multiline multi-line compare', 'area': 'area volume', 'stacked': 'stacked segment', 'radar': 'radar spider skill', 'gauge': 'gauge speedometer meter', 'ring': 'circular ring progress percent', 'counter': 'counter counting number milestone', 'comparison': 'comparison before versus', 'bubble': 'bubble-chart scatter positioning', 'waterfall': 'waterfall cashflow', 'dashboard': 'dashboard kpi', 'heatmap': 'heatmap activity', 'race': 'race racing', 'hexgrid': 'hex hexagon', 'gridwave': 'gridwave dots', 'bubbles': 'bubbles bokeh', 'waves': 'wave aurora', 'network': 'network plexus connection', 'hudframe': 'hudframe frame overlay', 'viewfinder': 'viewfinder camera rec'}
WORDS = {**NEW, "hbars": "horizontal ranking category", "bars": "bar column growth sales revenue", "line": "line trend stock market",
         "donut": "pie donut share portfolio", "kpi": "kpi statistic counter dashboard summary", "timeline": "timeline roadmap journey process steps plan",
         "particles": "particle star space dust bokeh", "hud": "hud tech interface loading futuristic", "globe": "globe world earth global network"}
TOPICS = ["Monthly Revenue", "Renewable Energy Mix", "Cyber Security", "Product Roadmap", "Online Sales", "Investment Portfolio",
          "Healthcare Analytics", "Website Traffic", "Logistics Performance", "Education Statistics", "Cloud Computing", "Electric Vehicles",
          "Marketing Campaign", "Smart Farming", "Global Trade", "Artificial Intelligence"]

def read_prompts(path):
    """Returns list of dicts. Excel/CSV: first row = headers (prompt, title, template, theme, labels, values)."""
    p = Path(path); ext = p.suffix.lower()
    if ext == ".xlsx":
        with zipfile.ZipFile(p) as z:
            text = lambda s: "".join(re.findall(r"<t[^>]*>([^<]*)</t>", s)).replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
            shared = [text(s) for s in re.findall(r"<si>(.*?)</si>", z.read("xl/sharedStrings.xml").decode(), re.S)] if "xl/sharedStrings.xml" in z.namelist() else []
            rows = []
            for row in re.findall(r"<row[^>]*?(?<!/)>(.*?)</row>", z.read("xl/worksheets/sheet1.xml").decode(), re.S):
                cells = {}
                for ref, attr, body in re.findall(r'<c r="([A-Z]+)\d+"([^>]*?)(?<!/)>(.*?)</c>', row, re.S):
                    v = re.search(r"<v>(.*?)</v>", body)
                    cells[ref] = shared[int(v[1])] if 't="s"' in attr and v else (v[1] if v else text(body))
                rows.append(cells)
        if not rows: return []
        head = {k: v.strip().lower() for k, v in rows[0].items()}
        if "prompt" not in head.values() and "title" not in head.values():
            return [{"prompt": " ".join(r.values())} for r in rows if r]
        return [{head[k]: v for k, v in r.items() if k in head} for r in rows[1:] if r]
    if ext == ".csv":
        with open(p, encoding="utf-8-sig", newline="") as fh:
            return [{k.strip().lower(): v for k, v in r.items() if k} for r in csv.DictReader(fh)]
    if ext == ".pdf":
        r = subprocess.run(["python", "-X", "utf8", "-c", "import sys,pypdf;print('\\n'.join(x.extract_text() or '' for x in pypdf.PdfReader(sys.argv[1]).pages))", str(p)],
                           capture_output=True, encoding="utf-8", creationflags=NOWIN)
        if r.returncode: raise RuntimeError("PDF nahi parhi gayi. CMD mein chalayein: python -m pip install pypdf")
        txt = r.stdout
    else:
        txt = p.read_text(encoding="utf-8-sig", errors="replace")
    return [{"prompt": l.strip()} for l in txt.splitlines() if len(l.strip()) > 3]

BG = ("reticle", "matrix", "skyline", "equalizer", "topo", "spiral", "tunnel", "terrain", "sphere3d", "particles", "hexgrid", "gridwave", "bubbles", "waves", "network", "hudframe", "viewfinder")

def make_spec(row, seconds, key=None):
    rnd = random.Random(key)
    prompt = (row.get("prompt") or row.get("title") or "").strip()
    low = prompt.lower()
    t = (row.get("template") or "").strip().lower()
    if t not in WORDS:
        t = next((k for k, w in WORDS.items() if any(re.search(rf"\b{x}s?\b", low) for x in w.split())), rnd.choice(list(WORDS)))
    theme = (row.get("theme") or "").strip().lower()
    if theme not in THEMES:
        theme = next((c for c in THEMES if c in low), rnd.choice(THEMES))
    title = (row.get("title") or prompt or rnd.choice(TOPICS)).strip()[:60]
    n = rnd.randint(4, 7)
    labels = [x.strip() for x in str(row.get("labels") or "").split(",") if x.strip()]
    try: values = [abs(float(x)) for x in str(row.get("values") or "").split(",") if x.strip()]
    except ValueError: values = []
    n = max(2, min(8, len(values) or len(labels) or n))
    values = (values or [rnd.randint(20, 95) for _ in range(n)])[:n]
    step = {"timeline": "Phase", "bars": "Q", "line": "M"}.get(t, "Item")
    labels = (labels + [f"{step} {i + 1}" for i in range(len(labels), n)])[:n]
    if t in BG: title = ""
    back = (row.get("background") or "").strip().lower()
    return {"template": t, "theme": theme, "background": back if back in BACKS else rnd.choice(BACKS), "title": title, "labels": labels, "values": values,
            "seed": str(rnd.randrange(10 ** 9)), "seconds": seconds, "variant": int(float(row.get("variant") or 0))}

def make_meta(s):
    kind = {"bars": "bar chart", "hbars": "horizontal bar chart", "line": "line graph", "donut": "donut chart", "kpi": "statistics dashboard",
            "timeline": "timeline infographic", "particles": "floating particles background", "hud": "futuristic HUD interface", "globe": "rotating wireframe globe"}.get(s["template"], "motion graphic" if s["template"] == "custom" else s["template"] + (" background" if s["template"] in BG else " animation"))
    subject = s["title"] or f"abstract {s['theme']}"
    title = f"Animated {kind}, {subject}, {s['theme']} motion graphics"
    kws = [kind, *re.findall(r"[a-z]{3,}", subject.lower()), s["theme"], *kind.split(), "animation", "motion graphics", "background", "digital", "4k",
           "presentation", "modern", "concept", "technology"]
    if s["template"] not in (*BG, "globe", "hud"): kws += ["infographic", "data", "chart", "business", "analytics", "report", "statistics", "finance", "growth", "information"]
    tech = s["template"] in (*BG, "globe", "hud")
    return {"title_long": title, "title_short": title[:100], "description": title, "keywords": list(dict.fromkeys(kws))[:49],
            "adobe_cat": "19" if tech else "3", "shutter_cats": "Technology,Backgrounds/Textures" if tech else "Business/Finance,Technology"}

def run(app, cmd, log_tail):
    env = None
    if "render" in cmd[:4]:  # low RAM laptop: one browser tab, light frames, temp files on the output drive
        cmd = [x for x in cmd if not x.startswith("--image-format")] + ["--concurrency=1", "--image-format=jpeg", "--jpeg-quality=95", "--timeout=120000"]
        temp = Path(app.vars["dest"].get()) / "_temp"; temp.mkdir(parents=True, exist_ok=True)
        env = {**os.environ, "TEMP": str(temp), "TMP": str(temp)}
    p = subprocess.Popen(cmd, cwd=PROJ, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace", creationflags=NOWIN)
    app.rm_proc = p; app.ctx.procs.add(p)
    for line in p.stdout:
        log_tail.append(line.strip()); del log_tail[:-8]
    p.wait(); app.ctx.procs.discard(p); app.ctx.check()
    return p.returncode

def page(app, f):
    v = app.var
    app.rm_file, app.rm_proc = v("rm_file", ""), None
    app.rm_logo, app.rm_brand, app.rm_jpg = v("rm_logo", ""), v("rm_brand", ""), v("rm_jpg", "Yes")
    action, design = v("rm_action", "Make videos"), v("rm_design", "Templates")
    if action.get() not in ACTIONS: action.set("Make videos")
    c = app.card(f, "1. Prompts"); c.pack(fill="x", pady=4)
    browse(row_frame(c), "Excel / prompts file", app.rm_file, PROMPT_TYPES)
    r = row_frame(c); pick(r, "Action", action, ACTIONS, 160); pick(r, "Video design", design, ["Templates", "AI custom"], 120)
    c = app.card(f, "2. Video settings"); c.pack(fill="x", pady=4)
    r = row_frame(c)
    pick(r, "Size", v("rm_res", "4K"), ["HD", "4K", "8K"], 80); pick(r, "Seconds", v("rm_sec", "10"), ["8", "10", "15", "20"], 80)
    pick(r, "Auto videos (file khali ho)", v("rm_count", "10"), ["5", "10", "20", "50"], 80); pick(r, "JPG image", app.rm_jpg, ["Yes", "No"], 80)
    c = app.card(f, "3. AI (optional)"); c.pack(fill="x", pady=4)
    r = row_frame(c); text(r, "Topic", v("rm_idea", ""), 260, "cyber security"); text(r, "API keys", v("rm_key", ""), 300, "Gemini / Groq, comma se", True)
    c = app.card(f, "4. Client branding (stock ke liye khali chhorein)"); c.pack(fill="x", pady=4)
    r = row_frame(c); browse(r, "Logo", app.rm_logo, [("Logo", "*.png *.jpg *.jpeg")])
    text(row_frame(c), "Brand color", app.rm_brand, 100, "#ff6600")

def reel_page(app, f):
    v = app.var
    if v("rm_voice", "Aria (English)").get() == "Yes": app.vars["rm_voice"].set("Aria (English)")
    c = app.card(f, "1. Script (file YA topic)"); c.pack(fill="x", pady=4)
    browse(row_frame(c), "Script file", v("rl_file", ""), PROMPT_TYPES)
    r = row_frame(c); text(r, "AI topic", v("rl_idea", ""), 260, "cyber security tips"); text(r, "API keys", v("rm_key", ""), 300, "Gemini / Groq, comma se", True)
    c = app.card(f, "2. Look"); c.pack(fill="x", pady=4)
    r = row_frame(c)
    pick(r, "Kitni reels", v("rm_reels", "1"), ["1", "3", "5", "10"], 80); pick(r, "Background", v("rm_look", "Random"), ["Random", *LOOKS]); pick(r, "Text style", v("rm_style", "Random"), ["Random", *STYLES])
    c = app.card(f, "3. Sound"); c.pack(fill="x", pady=4)
    pick(row_frame(c), "Voice", app.vars["rm_voice"], [*VOICES, "Windows", "No"], 160)
    browse(row_frame(c), "Music (optional)", v("rm_music", ""), [("Music", "*.mp3 *.wav")])

ACTIONS = ["Make videos", "Preview only", "AI ideas"]
FIELDS = "prompt title template theme background labels values variant".split()

def save_ideas(app, rows, name):
    d = Path(app.vars["dest"].get()) / "REMOTION"; d.mkdir(parents=True, exist_ok=True)
    f = d / f"{name}_{time.strftime('%Y%m%d_%H%M%S')}.csv"
    with open(f, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, FIELDS, extrasaction="ignore"); w.writeheader()
        for r in rows:
            w.writerow({k: ",".join(map(str, v)) if isinstance(v, list) else v for k, v in r.items()})
    app.ui(lambda: app.rm_file.set(str(f)))
    app.ctx.log(f"{len(rows)} ideas save huin: {f}\nAb Action 'Preview only' ya 'Make videos' chunein.")

REEL_COLORS = {"blue": ["#061426", "#3b9dff", "#7cf0ff"], "purple": ["#140b2a", "#9b5cff", "#ff7ae0"], "gold": ["#191205", "#ffc233", "#ff7a1a"],
               "green": ["#04170f", "#2ee59d", "#c6f24e"], "red": ["#1c0710", "#ff5c7a", "#ffb199"]}

def data_uri(path, kind):
    return f"data:{kind};base64," + base64.b64encode(Path(path).read_bytes()).decode()

def speak(text, wav):
    """Offline Windows voice."""
    if sys.platform != "win32": return False
    ps = ("Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
          "$s.SetOutputToWaveFile($env:HZ_WAV); $s.Speak($env:HZ_TEXT); $s.Dispose()")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], env={**os.environ, "HZ_TEXT": text, "HZ_WAV": str(wav)}, creationflags=NOWIN)
    return r.returncode == 0 and Path(wav).exists()

VOICES = {"Aria (English)": "en-US-AriaNeural", "Guy (English)": "en-US-GuyNeural", "Uzma (Urdu)": "ur-PK-UzmaNeural", "Asad (Urdu)": "ur-PK-AsadNeural"}
LOOKS, STYLES = ["mesh", "grid", "bokeh", "waves", "stripes"], ["karaoke", "pop", "slide", "box", "type"]

def voice_over(app, log, text, stem):
    """Returns (data_uri, seconds) or None. Neural voice through the free edge-tts package, else Windows voice."""
    choice = app.vars["rm_voice"].get()
    if choice == "No": return None
    if choice != "Windows" and not app.edge_dead:
        mp3 = Path(f"{stem}.mp3")
        def tts():
            return subprocess.run(["python", "-m", "edge_tts", "--voice", VOICES.get(choice, "en-US-AriaNeural"), f"--text={text}", "--write-media", str(mp3)],
                                  capture_output=True, encoding="utf-8", errors="replace", creationflags=NOWIN)
        r = tts()
        if r.returncode:  # not installed or old version
            log("AI voice install / update ho rahi hai...")
            subprocess.run(["python", "-m", "pip", "install", "--upgrade", "edge-tts"], capture_output=True, creationflags=NOWIN)
            r = tts()
        if not r.returncode and mp3.exists() and mp3.stat().st_size > 1000:
            return data_uri(mp3, "audio/mpeg"), mp3.stat().st_size * 8 / 48000
        app.edge_dead = True
        log("AI voice nahi chali. Wajah: " + ((r.stderr or "").strip().splitlines() or ["pata nahi"])[-1][:250])
        log("Urdu reel bina awaaz banegi." if "Urdu" in choice else "Is run mein Windows voice use hogi.")
    if "Urdu" in choice: return None
    wav = Path(f"{stem}.wav")
    if not speak(text, wav): return None
    raw = wav.read_bytes()
    return data_uri(wav, "audio/wav"), (len(raw) - 44) / max(1, int.from_bytes(raw[28:32], "little"))

def make_reel(app, dest, log, base, tail):
    path, idea, key = (app.vars[k].get().strip() for k in ("rl_file", "rl_idea", "rm_key"))
    app.edge_dead = False
    count = int(app.vars["rm_reels"].get())
    scripts = []
    if path.lower().endswith(".txt"):  # khali line = agla script
        text = Path(path).read_text(encoding="utf-8-sig", errors="replace")
        scripts = [[l.strip() for l in part.splitlines() if l.strip()] for part in re.split(r"\n\s*\n", text)]
    elif path:
        scripts = [[(r.get("prompt") or r.get("title") or "").strip() for r in read_prompts(path)]]
    elif idea and not key:
        scripts = [re.split(r"(?<=[.!?])\s+", idea)]
    scripts = [x for x in scripts if x]
    ai = not scripts and idea and key
    if not scripts and not ai: raise RuntimeError("Reel ke liye script file dein, ya AI topic aur API key likhein.")
    total = count if ai else len(scripts) * count
    out = dest / "REELS" / time.strftime("%Y%m%d_%H%M%S"); out.mkdir(parents=True, exist_ok=True)
    looks, styles, colors = (random.sample(x, len(x)) for x in (LOOKS, STYLES, list(REEL_COLORS.values())))
    for n in range(total):
        app.ctx.check()
        lines = ask_ai(key, f"Write a fresh 30 second vertical video script about: {idea}. Version {n + 1}, use a different hook and angle. "
                       f"Language: {'Urdu' if 'Urdu' in app.vars['rm_voice'].get() else 'simple English'}. Return only JSON: an object with key lines, a list of 5 to 7 short sentences.")["lines"] if ai else scripts[n % len(scripts)]
        scenes = []
        for i, text in enumerate([str(x).strip()[:180] for x in lines if str(x).strip()][:15]):
            scene = {"text": text, "frames": max(75, len(text.split()) * 14)}
            v = voice_over(app, log, text, out / f"voice_{n}_{i}")
            if v: scene.update(voice=v[0], frames=int(v[1] * 30) + 12)
            scenes.append(scene)
        pick = lambda name, mine: app.vars[name].get() if app.vars[name].get() != "Random" else mine[n % len(mine)]
        props = {"scenes": scenes, "colors": colors[n % len(colors)], "look": pick("rm_look", looks), "style": pick("rm_style", styles), "seed": str(random.random())}
        music = app.vars["rm_music"].get().strip()
        if music: props["music"] = data_uri(music, "audio/wav" if music.lower().endswith(".wav") else "audio/mpeg")
        pf = out / "props.json"; pf.write_text(json.dumps(props), encoding="utf-8")
        name = out / f"reel_{n + 1:02d}_{props['look']}_{props['style']}.mp4"
        log(f"Reel {n + 1}/{total}: {name.name}")
        if run(app, base + ["render", "src/index.jsx", "Reel", str(name), f"--props={pf}", "--codec=h264", "--crf=17"], tail):
            raise RuntimeError("Reel render fail: " + " | ".join(tail))
        app.set_overall((n + 1) / total, 0, None, f"{n + 1}/{total} reels")
    for f in [out / "props.json", *out.glob("voice_*")]: f.unlink()
    log(f"Reels tayyar: {out}")
    if sys.platform == "win32": os.startfile(out)

def ai_ideas(app):
    key, idea = app.vars["rm_key"].get().strip(), app.vars["rm_idea"].get().strip()
    if not key or not idea: raise RuntimeError("API key aur topic dono likhein.")
    data = ask_ai(key, f"Give {app.vars['rm_count'].get()} stock video ideas about: {idea}. Return only JSON: an object with key ideas, a list of objects with keys "
                  f"prompt, title (max 40 chars, no brand names), template (one of {list(WORDS)}), theme (one of {THEMES}), labels (up to 6 strings), values (numbers 10-95).")
    save_ideas(app, data["ideas"], "AI")

def ask_ai(keys, question):
    """Many keys allowed (comma separated). gsk_... = Groq, others = Gemini. Moves to the next on limit or busy."""
    tries = []
    for k in filter(None, (x.strip() for x in re.split(r"[,; ]+", keys))):
        models = ["openai/gpt-oss-120b", "openai/gpt-oss-20b"] if k.startswith("gsk_") else ["gemini-flash-latest", "gemini-flash-lite-latest"]
        tries += [(m, k) for m in models]
    last = "key khali hai"
    for round_ in range(2):
        for model, k in tries:
            if model.startswith("openai/"):
                url, head = "https://api.groq.com/openai/v1/chat/completions", {"Authorization": f"Bearer {k}"}
                body = {"model": model, "messages": [{"role": "user", "content": question}], "response_format": {"type": "json_object"}}
            else:
                url, head = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", {"x-goog-api-key": k}
                body = {"contents": [{"parts": [{"text": question}]}], "generationConfig": {"responseMimeType": "application/json"}}
            req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json", "User-Agent": "HamzaEnhancer/14", **head})
            try:
                with urllib.request.urlopen(req, timeout=90) as r: d = json.load(r)
                text = d["choices"][0]["message"]["content"] if "choices" in d else d["candidates"][0]["content"]["parts"][0]["text"]
                return json.loads(text)
            except urllib.error.HTTPError as e:
                last = f"{model}: error {e.code} {e.read().decode(errors='replace')[:150]}"
            except (OSError, ValueError, KeyError) as e:
                last = f"{model}: {e}"
        time.sleep(8)
    raise RuntimeError("Koi bhi AI key abhi nahi chali. " + last)

def ai_design(key, prompt):
    d = ask_ai(key, f"Design an animated 1920x1080 motion graphic for: {prompt}. Dark background. Return only JSON: an object with key elements, a list of 10 to 30 objects. "
               "Each: type (circle|ring|rect|path|text), x, y, w, h, color (hex), opacity, anim (float|spin|pulse|rise|drift|none), delay (0-4), "
               "count (1, or up to 40 to scatter copies), d (SVG path, only for path), text (only for text, short). Build recognisable objects from the shapes, no brands.")
    return d["elements"]

def sales_report(app, path):
    if not path.lower().endswith(".csv"): raise RuntimeError("File khane mein earnings wali CSV chunein.")
    total = {}
    with open(path, encoding="utf-8-sig", errors="replace", newline="") as fh:
        for r in csv.DictReader(fh):
            m = re.search(r"\d{3}_([a-z0-9]+)_([a-z]+)_\d+", " ".join(str(v) for v in r.values()))
            money = next((v for k, v in r.items() if k and re.search("royalt|earning|amount|commission|price", k, re.I)), "0")
            if m:
                n, s = total.get(m.groups(), (0, 0.0))
                total[m.groups()] = (n + 1, s + float(re.sub(r"[^\d.]", "", money or "") or 0))
    if not total: raise RuntimeError("Is CSV mein tool wale file names (001_bars_blue_...) nahi mile.")
    for (t, c), (n, s) in sorted(total.items(), key=lambda x: (-x[1][1], -x[1][0]))[:10]:
        app.ctx.log(f"{t} / {c}: {n} sales, {s:.2f}")

def check(jpg, hashes):
    """Returns reason if the frame is blank or nearly the same as an earlier one."""
    from PIL import Image, ImageFilter
    im = Image.open(jpg).convert("RGB").resize((192, 108))
    edges = im.convert("L").filter(ImageFilter.FIND_EDGES).crop((4, 4, 188, 104))
    if sum(edges.histogram()[25:]) < 40: return "khali frame"
    g = list(im.convert("L").resize((9, 8)).getdata())
    h = [g[y * 9 + x] > g[y * 9 + x + 1] for y in range(8) for x in range(8)]
    avg = im.resize((1, 1)).getpixel((0, 0))
    for h2, a2 in hashes:
        if sum(a != b for a, b in zip(h, h2)) <= 3 and sum(abs(a - b) for a, b in zip(avg, a2)) < 20: return "duplicate jaisi"
    hashes.append((h, avg))
    return ""

def logged(app, task):
    dest = Path(app.vars["dest"].get()) / "REMOTION"; dest.mkdir(parents=True, exist_ok=True)
    def log(m):
        app.ctx.log(m)
        with open(dest / "render_log.txt", "a", encoding="utf-8") as fh: fh.write(f"{time.strftime('%H:%M:%S')} {m}\n")
    try: task(dest, log)
    except Exception as e:
        log("STOP dabaya gaya." if type(e).__name__ == "Cancelled" else traceback.format_exc())
        raise

def job(app):
    logged(app, lambda dest, log: work(app, dest, log))

def reel_job(app):
    logged(app, lambda dest, log: make_reel(app, dest, log, *setup(app, log)))

def row_frame(card):
    r = ctk.CTkFrame(card, fg_color="transparent"); r.pack(fill="x", padx=14, pady=5)
    return r

def text(r, label, var, width, hint="", secret=False):
    ctk.CTkLabel(r, text=label).pack(side="left", padx=(0, 6))
    ctk.CTkEntry(r, textvariable=var, width=width, placeholder_text=hint, show="*" if secret else "").pack(side="left", padx=(0, 16))

def pick(r, label, var, values, width=110):
    ctk.CTkLabel(r, text=label).pack(side="left", padx=(0, 6))
    ctk.CTkOptionMenu(r, variable=var, values=values, width=width).pack(side="left", padx=(0, 16))

def browse(r, label, var, types):
    ctk.CTkLabel(r, text=label).pack(side="left", padx=(0, 6))
    ctk.CTkButton(r, text="Browse", width=80, command=lambda: var.set(filedialog.askopenfilename(filetypes=types))).pack(side="left")
    ctk.CTkButton(r, text="Clear", width=60, command=lambda: var.set("")).pack(side="left", padx=6)
    ctk.CTkEntry(r, textvariable=var, width=380).pack(side="left")

PROMPT_TYPES = [("Prompts", "*.xlsx *.csv *.txt *.pdf")]

def setup(app, log):
    node, npm = shutil.which("node"), shutil.which("npm")
    if not node or not npm: raise RuntimeError("Node.js nahi mila. nodejs.org se LTS install karein, computer restart karein.")
    tail = []
    cli = PROJ / "node_modules" / "@remotion" / "cli" / "remotion-cli.js"
    if not cli.exists():
        log("Pehli baar: Remotion install ho raha hai (internet chahiye)...")
        if run(app, [npm, "install", "--no-audit", "--no-fund"], tail) or not cli.exists(): raise RuntimeError("npm install fail: " + " | ".join(tail))
    return [node, str(cli)], tail

def work(app, dest, log):
    action = app.vars["rm_action"].get()
    if action.startswith("AI"): return ai_ideas(app)
    base, tail = setup(app, log)
    node, cli = base
    path, sec, res = app.vars["rm_file"].get().strip(), int(app.vars["rm_sec"].get()), app.vars["rm_res"].get()
    rows = read_prompts(path) if path else [{"title": t} for t in random.sample(TOPICS * 4, int(app.vars["rm_count"].get()))]
    if not rows: raise RuntimeError("File mein koi prompt nahi mila.")
    logo, brand = app.vars["rm_logo"].get().strip(), app.vars["rm_brand"].get().strip()
    if brand and not re.fullmatch(r"#[0-9a-fA-F]{6}", brand): raise RuntimeError("Brand color aise likhein: #ff6600")
    extra = {"brand": brand} if brand else {}
    if logo:
        extra["logo"] = f"data:image/{'png' if logo.lower().endswith('.png') else 'jpeg'};base64," + base64.b64encode(Path(logo).read_bytes()).decode()
    preview = action == "Preview only"
    # same file + settings = same folder, so finished videos are skipped (resume)
    tag = f"{Path(path).stem if path else time.strftime('%Y%m%d_%H%M%S')}_{res}_{sec}s" + (f"_{brand[1:]}" if brand else "") + ("_logo" if logo else "")
    out = dest / (("PREVIEW_" if preview else "") + tag)
    ready, bad = out / "Ready", out / "Check"
    for d in (ready, bad): d.mkdir(parents=True, exist_ok=True)
    props, hashes, done, stills, t0 = out / "props.json", [], [], [], time.time()
    scale = {"HD": 1, "4K": 2, "8K": 4}[res]
    def still(target, sc):
        return run(app, base + ["still", "src/index.jsx", "Stock", str(target), f"--props={props}", f"--frame={sec * 30 - 1}", f"--scale={sc}", "--image-format=jpeg"], tail)
    free = shutil.disk_usage(out).free / 1e9
    log(f"Disk par khali jagah: {free:.1f} GB")
    if free < 5: raise RuntimeError("Output wali drive par 5 GB se kam jagah hai. Jagah khali karein ya doosri drive chunein.")
    for i, row in enumerate(rows):
        app.ctx.check()
        s = {**make_spec(row, sec, f"{i}|{sorted(row.items())}"), **extra}
        ai_mode = app.vars["rm_design"].get() == "AI custom" or str(row.get("template")).strip().lower() == "ai"
        if ai_mode: s["template"] = "custom"
        stem = f"{i + 1:03d}_{s['template']}_{s['theme']}_{s['seed'][:5]}"
        old = next((d for d in (ready, bad) if (d / f"{stem}.mp4").exists()), None)
        if old:
            log(f"[{i + 1}/{len(rows)}] pehle se bani hui: {stem}")
        else:
            if ai_mode:
                key = app.vars["rm_key"].get().strip()
                if not key: raise RuntimeError("AI custom design ke liye API key likhein.")
                s["elements"] = ai_design(key, row.get("prompt") or row.get("title"))
            props.write_text(json.dumps(s), encoding="utf-8")
            log(f"[{i + 1}/{len(rows)}] {stem}")
            jpg = out / f"{stem}.jpg"
            if still(jpg, 0.25 if preview else scale): log("   FAIL: " + " | ".join(tail)); continue
            why = check(jpg, hashes)
            if why: log(f"   Check folder: {why}")
            if preview:
                jpg.replace((bad if why else ready) / jpg.name); continue
            old = bad if why else ready
            part = out / f"{stem}.part.mp4"
            if run(app, base + ["render", "src/index.jsx", "Stock", str(part), f"--props={props}", "--codec=h264", "--crf=14",
                                "--image-format=png", "--muted", f"--scale={scale}"], tail):
                log("   FAIL: " + " | ".join(tail)); continue
            if app.vars["rm_jpg"].get() == "Yes": jpg.replace(old / jpg.name)
            else: jpg.unlink()
            part.replace(old / f"{stem}.mp4")
        if old == ready and not (logo or brand):
            done.append((f"{stem}.mp4", make_meta(s)))
            if (ready / f"{stem}.jpg").exists(): stills.append((f"{stem}.jpg", make_meta(s)))
            for plat in ("Adobe Stock", "Shutterstock"):
                slug = plat.replace(" ", "_")
                meta.write_platform_csv(str(ready / f"{slug}.csv"), plat, done)
                if stills: meta.write_platform_csv(str(ready / f"{slug}_images.csv"), plat, stills)
        app.set_overall((i + 1) / len(rows), time.time() - t0, None, f"{i + 1}/{len(rows)}")
    props.unlink(missing_ok=True)
    good, held = len(list(ready.glob("*.mp4" if not preview else "*.jpg"))), len(list(bad.glob("*.mp4" if not preview else "*.jpg")))
    log(f"Ready: {good}   Check: {held}   Fail: {len(rows) - good - held}   Folder: {out}")
    if not good + held: raise RuntimeError("Ek bhi file nahi bani. REMOTION folder ki render_log.txt bhej dein.")
    if sys.platform == "win32": os.startfile(ready if good else bad)
