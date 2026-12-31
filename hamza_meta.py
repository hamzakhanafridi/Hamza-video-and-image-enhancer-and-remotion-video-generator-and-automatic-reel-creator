"""
Hamza Enhancer - metadata engine (multi-provider / multi-key), per-site CSV profiles, IPTC/XMP embedding.
Platform limits/columns live in PLATFORMS below - edit this file (or replace it with an updated one) when a site changes its format.
"""
import base64, csv, io, json, re, struct, subprocess, tempfile, threading, time, shutil
import urllib.request, urllib.error
from pathlib import Path
from PIL import Image, ImageOps

import hamza_core as core
from hamza_core import ADOBE_CATEGORIES, SHUTTER_CATEGORIES, BANNED, AllExhausted, NOFLAG, probe

UA = "Mozilla/5.0 HamzaEnhancer/3.0"


class ApiError(Exception):
    def __init__(self, status, msg):
        super().__init__(f"HTTP {status}: {msg[:200]}")
        self.status, self.msg = status, msg


def _http_json(url, body, headers, timeout=120):
    h = {"Content-Type": "application/json", "User-Agent": UA}
    h.update(headers)
    req = urllib.request.Request(url, json.dumps(body).encode(), h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise ApiError(e.code, e.read().decode("utf-8", "replace")[:500])
    except urllib.error.URLError as e:
        raise ApiError(0, str(e.reason))
    except (TimeoutError, OSError) as e:
        raise ApiError(0, str(e))


def _b64(b):
    return base64.b64encode(b).decode()


def call_gemini(key, model, jpg, prompt):
    d = _http_json(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                   {"contents": [{"parts": [{"inline_data": {"mime_type": "image/jpeg", "data": _b64(jpg)}}, {"text": prompt}]}],
                    "generationConfig": {"temperature": 0.4}}, {"x-goog-api-key": key})
    try:
        return d["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError):
        raise ApiError(-1, "empty/blocked response")


def _openai_like(url):
    def f(key, model, jpg, prompt):
        d = _http_json(url, {"model": model, "temperature": 0.4, "max_tokens": 900, "messages": [{"role": "user", "content": [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + _b64(jpg)}}]}]},
            {"Authorization": "Bearer " + key})
        try:
            return d["choices"][0]["message"]["content"]
        except (KeyError, IndexError):
            raise ApiError(-1, "empty response")
    return f


def call_claude(key, model, jpg, prompt):
    d = _http_json("https://api.anthropic.com/v1/messages",
                   {"model": model, "max_tokens": 900, "messages": [{"role": "user", "content": [
                       {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": _b64(jpg)}},
                       {"type": "text", "text": prompt}]}]},
                   {"x-api-key": key, "anthropic-version": "2023-06-01"})
    return "".join(c.get("text", "") for c in d.get("content", []))


# name -> (label, fn, default model, suggested models, seconds between requests per key)
PROVIDERS = {
    "gemini": ("Google Gemini  (FREE)", call_gemini, "gemini-2.5-flash-lite",
               ["gemini-2.5-flash-lite", "gemini-2.5-flash", "gemini-3.5-flash", "gemini-2.0-flash"], 4.5),
    "groq": ("Groq  (FREE)", _openai_like("https://api.groq.com/openai/v1/chat/completions"), "qwen/qwen3.8-27b",
             ["qwen/qwen3.8-27b", "meta-llama/llama-4-scout-17b-16e-instruct"], 2.5),
    "xai": ("xAI Grok", _openai_like("https://api.x.ai/v1/chat/completions"), "grok-4", ["grok-4", "grok-2-vision-1212"], 1.0),
    "claude": ("Claude  (Anthropic)", call_claude, "claude-haiku-5-5", ["claude-haiku-5-5", "claude-sonnet-5-5"], 1.0),
}


class MetaEngine:
    """Thread-safe: every (provider,key) is a slot; slots are used round-robin with per-key rate spacing."""
    def __init__(self, providers, ctx):
        self.ctx, self.lock, self.i = ctx, threading.Lock(), 0
        per = []
        for p in providers:
            lab, _fn, _dm, _ms, gap = PROVIDERS[p["name"]]
            keys = []
            for k in p["keys"]:
                k = k.strip()
                if k and k not in keys:
                    keys.append(k)
            per.append([{"name": p["name"], "label": lab.split("  ")[0], "key": k, "n": j + 1, "model": p["model"], "gap": gap,
                         "ready": 0.0, "until": 0.0, "dead": False, "ok": 0} for j, k in enumerate(keys)])
        self.slots = []
        for r in range(max((len(x) for x in per), default=0)):  # interleave providers
            for x in per:
                if r < len(x):
                    self.slots.append(x[r])

    def alive(self):
        return sum(1 for s in self.slots if not s["dead"])

    def _acquire(self):
        with self.lock:
            live = [s for s in self.slots if not s["dead"]]
            if not live:
                raise AllExhausted("Saari keys limit par hain ya invalid hain.")
            now = time.time()
            for _ in range(len(self.slots)):
                s = self.slots[self.i % len(self.slots)]
                self.i += 1
                if not s["dead"] and s["until"] <= now and s["ready"] <= now:
                    s["ready"] = now + s["gap"]
                    return s
            return min(max(s["until"], s["ready"]) for s in live) - now

    def generate(self, jpg, kind, opts):
        prompt = build_prompt(kind, opts)
        log, tries = self.ctx.log, 0
        while tries < 60:
            self.ctx.check()
            s = self._acquire()
            if not isinstance(s, dict):
                time.sleep(min(max(s, 0.2), 2.0))
                continue
            tag = f"{s['label']} key#{s['n']}"
            try:
                res = parse_meta(PROVIDERS[s["name"]][1](s["key"], s["model"], jpg, prompt), opts)
                s["ok"] += 1
                return res, tag
            except ApiError as e:
                tries += 1
                msg = e.msg.lower()
                with self.lock:
                    if e.status == 429:
                        if "perday" in msg or "per day" in msg or "daily" in msg:
                            s["dead"] = True; log(f"   {tag}: daily limit khatam - ye key band, baqi keys chalengi.")
                        else:
                            s["until"] = time.time() + 65; log(f"   {tag}: rate limit - 65s ruk kar wapas.")
                    elif e.status in (401, 403) or (e.status == 400 and ("api key" in msg or "api_key" in msg)):
                        s["dead"] = True; log(f"   {tag}: key invalid/disabled - band.")
                    elif e.status == 404:
                        s["dead"] = True; log(f"   {tag}: model '{s['model']}' nahi mila - model name badal kar dekhein.")
                    elif e.status == 0 or e.status >= 500:
                        s["until"] = time.time() + 5
                    else:
                        raise RuntimeError(str(e))
            except (ValueError, json.JSONDecodeError):
                tries += 1
        raise RuntimeError("AI ka jawab sahi nahi mila")


def get_preview_jpg(path, kind):
    if kind == "i":
        img = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
        img.thumbnail((1024, 1024))
    else:
        info = probe(path)
        tmp = Path(tempfile.mkdtemp(prefix="hamza_prev_"))
        try:
            f = tmp / "f.jpg"
            subprocess.run([core.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{max(0.0, info['dur'] * 0.3):.2f}", "-i", str(path),
                            "-frames:v", "1", "-vf", "scale=1024:-2", "-q:v", "3", str(f)], capture_output=True, creationflags=NOFLAG)
            if not f.exists():
                raise RuntimeError("frame nahi nikal saka")
            img = Image.open(f).convert("RGB"); img.load()
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    b = io.BytesIO()
    img.save(b, "JPEG", quality=85)
    return b.getvalue()




# ------------------------------------------------------------------ prompt / parsing
def build_prompt(kind, o):
    what = "a frame from a stock video clip" if kind == "v" else "a stock photo/illustration/vector"
    ctx = f" Extra context from the contributor: {o['context']}." if o.get("context") else ""
    cats = ('"adobe_category" (integer 1-21: ' + ", ".join(f"{k}={v}" for k, v in ADOBE_CATEGORIES.items()) + "), "
            '"shutter_categories" (array of exactly 2 names chosen only from: ' + ", ".join(SHUTTER_CATEGORIES) + "), ")
    pr = '"prompt" (a detailed text-to-image prompt that could recreate this image), ' if o.get("ai") else ""
    return (f"You are an expert microstock metadata writer (Adobe Stock, Shutterstock, Freepik, Vecteezy, Dreamstime). This image is {what}.{ctx} "
            'Return ONLY valid JSON with keys: "title_short" (concise descriptive English title, 50-70 characters), '
            '"title_long" (natural descriptive English title, 100-190 characters, no keyword stuffing), '
            '"description" (one factual sentence of 15-30 words), ' + cats + pr +
            '"keywords" (exactly 50 relevant English keywords ranked by importance: concrete subjects first, then concept, mood, style, colors, use-case; '
            "single words or short phrases; no duplicates). Never use brand names, people names or trademarks. No trailing periods in titles."
            + (" Mention camera motion/style if visible." if kind == "v" else ""))


def clean_text(t):
    for b in BANNED:
        t = re.sub(rf"\b{re.escape(b)}\b", "", t, flags=re.I)
    return re.sub(r"\s{2,}", " ", t).strip(" ,-")


def parse_meta(text, o=None):
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("no json")
    d = json.loads(m.group(0))
    short = clean_text(str(d.get("title_short", d.get("title", ""))).strip().strip('"').rstrip("."))
    long_ = clean_text(str(d.get("title_long", d.get("title", short))).strip().strip('"').rstrip(".")) or short
    short = short or long_
    kw = d.get("keywords", [])
    if isinstance(kw, str):
        kw = kw.split(",")
    out = []
    for k in kw:
        k = str(k).strip().lower().strip(".")
        if k and k not in out and not any(re.search(rf"\b{re.escape(b)}\b", k) for b in BANNED):
            out.append(k)
    if not short or len(out) < 5:
        raise ValueError("empty fields")
    cat = ""
    try:
        c = int(d.get("adobe_category", 0))
        cat = c if c in ADOBE_CATEGORIES else ""
    except (TypeError, ValueError):
        pass
    cs = d.get("shutter_categories", [])
    cs = [c for c in cs if c in SHUTTER_CATEGORIES][:2] if isinstance(cs, list) else []
    desc = clean_text(str(d.get("description", long_)))
    return {"title_short": short, "title_long": long_, "description": desc, "keywords": out[:50], "adobe_cat": cat,
            "shutter_cats": ", ".join(cs), "prompt": str(d.get("prompt", "")).strip()}


# ------------------------------------------------------------------ platforms (one AI call -> exports for every site)
# cols: (header, source) - source is a field name, or "=literal".  verified=True: column layout confirmed; False: common layout, check against the site's template.
PLATFORMS = {
    "Adobe Stock": dict(title_max=200, desc_max=0, kw_max=49, delim=",", verified=True,
                        cols=[("Filename", "filename"), ("Title", "title"), ("Keywords", "keywords"), ("Category", "adobe_cat"), ("Releases", "=")]),
    "Shutterstock": dict(title_max=200, desc_max=200, kw_max=50, delim=",", verified=True,
                         cols=[("Filename", "filename"), ("Description", "description"), ("Keywords", "keywords"), ("Categories", "shutter_cats"),
                               ("Editorial", "=no"), ("Mature content", "=no"), ("illustration", "=no")]),
    "Freepik": dict(title_max=100, desc_max=0, kw_max=50, delim=";", verified=True,
                    cols=[("File name", "filename"), ("Title", "title"), ("Keywords", "keywords"), ("Prompt", "prompt"), ("Model", "model")]),
    "Vecteezy": dict(title_max=100, desc_max=200, kw_max=50, delim=",", verified=False,
                     cols=[("Filename", "filename"), ("Title", "title"), ("Description", "description"), ("Keywords", "keywords"), ("License", "=pro")]),
    "Dreamstime": dict(title_max=115, desc_max=200, kw_max=80, delim=",", verified=False,
                       cols=[("Filename", "filename"), ("Title", "title"), ("Description", "description"), ("Keywords", "keywords"), ("Category", "adobe_cat")]),
    "123RF": dict(title_max=100, desc_max=200, kw_max=50, delim=",", verified=False,
                  cols=[("Filename", "filename"), ("Description", "title"), ("Keywords", "keywords")]),
    "Pond5": dict(title_max=100, desc_max=500, kw_max=50, delim=",", verified=False,
                  cols=[("Filename", "filename"), ("Title", "title"), ("Description", "description"), ("Keywords", "keywords")]),
    "Getty / iStock": dict(title_max=100, desc_max=200, kw_max=50, delim=",", verified=False,
                           cols=[("Filename", "filename"), ("Title", "title"), ("Description", "description"), ("Keywords", "keywords")]),
    "Generic": dict(title_max=200, desc_max=0, kw_max=50, delim=",", verified=True,
                    cols=[("Filename", "filename"), ("Title", "title"), ("Description", "description"), ("Keywords", "keywords")]),
}


def _trim(t, n):
    if not n or len(t) <= n:
        return t
    cut = t[:n]
    return cut.rsplit(" ", 1)[0] if " " in cut else cut


def platform_row(name, meta, filename, cap=200, ai_model=""):
    p = PLATFORMS[name]
    lim = min(p["title_max"], cap or p["title_max"])
    title = meta["title_long"] if len(meta["title_long"]) <= lim else (meta["title_short"] if len(meta["title_short"]) <= lim else _trim(meta["title_short"], lim))
    kws = meta["keywords"][:p["kw_max"]]
    f = {"filename": filename, "title": title, "description": _trim(meta["description"], p["desc_max"]), "keywords": ", ".join(kws),
         "adobe_cat": meta.get("adobe_cat", ""), "shutter_cats": meta.get("shutter_cats", ""), "prompt": meta.get("prompt", ""), "model": ai_model}
    return [(c[1][1:] if c[1].startswith("=") else f.get(c[1], "")) for c in p["cols"]]


def write_platform_csv(path, name, rows):
    """rows: list of (filename, meta). Returns path."""
    p = PLATFORMS[name]
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=p["delim"])
        w.writerow([c[0] for c in p["cols"]])
        for fn, meta in rows:
            w.writerow(platform_row(name, meta, fn, meta.get("_cap", 200), meta.get("_model", "")))


# ------------------------------------------------------------------ embed IPTC + XMP into JPEG (Adobe Stock reads these on upload)
def _esc(t):
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _iptc(title, desc, kws):
    def ds(rec, num, val):
        v = val.encode("utf-8")
        return b"\x1c" + bytes([rec, num]) + struct.pack(">H", len(v)) + v
    d = ds(1, 90, "\x1b%G") + ds(2, 5, title[:64]) + ds(2, 105, title[:256]) + ds(2, 120, desc[:2000])
    for k in kws[:200]:
        d += ds(2, 25, k[:64])
    if len(d) % 2:
        d += b"\x00"
    irb = b"8BIM\x04\x04\x00\x00" + struct.pack(">I", len(d)) + d
    payload = b"Photoshop 3.0\x00" + irb
    return b"\xff\xed" + struct.pack(">H", len(payload) + 2) + payload


def _xmp(title, desc, kws):
    bag = "".join(f"<rdf:li>{_esc(k)}</rdf:li>" for k in kws)
    x = ('<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?><x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
         '<rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/">'
         f'<dc:title><rdf:Alt><rdf:li xml:lang="x-default">{_esc(title)}</rdf:li></rdf:Alt></dc:title>'
         f'<dc:description><rdf:Alt><rdf:li xml:lang="x-default">{_esc(desc)}</rdf:li></rdf:Alt></dc:description>'
         f'<dc:subject><rdf:Bag>{bag}</rdf:Bag></dc:subject></rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end="w"?>').encode("utf-8")
    payload = b"http://ns.adobe.com/xap/1.0/\x00" + x
    return b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload


def embed_jpeg(src, dst, title, desc, kws):
    data = Path(src).read_bytes()
    if data[:2] != b"\xff\xd8":
        raise ValueError("JPEG nahi hai")
    i, segs = 2, []
    while i + 4 <= len(data) and data[i] == 0xFF:
        mk = data[i + 1]
        if mk == 0xDA:
            break
        ln = struct.unpack(">H", data[i + 2:i + 4])[0]
        segs.append((mk, data[i:i + 2 + ln])); i += 2 + ln
    rest = data[i:]
    keep = [(m, s) for m, s in segs if not (m == 0xED and s[4:18] == b"Photoshop 3.0\x00") and not (m == 0xE1 and s[4:32] == b"http://ns.adobe.com/xap/1.0/\x00"[:28])]
    head = [s for m, s in keep if m in (0xE0, 0xE1)]
    tail = [s for m, s in keep if m not in (0xE0, 0xE1)]
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    Path(dst).write_bytes(b"\xff\xd8" + b"".join(head) + _xmp(title, desc, kws) + _iptc(title, desc, kws) + b"".join(tail) + rest)


def embed_video(src, dst, title, desc, kws, ctx):
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    rc, err = core.run_cmd([core.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", src, "-map", "0", "-c", "copy",
                            "-metadata", f"title={title}", "-metadata", f"description={desc}", "-metadata", f"comment={', '.join(kws)}",
                            "-metadata", f"keywords={', '.join(kws)}", dst], ctx)
    if rc != 0:
        raise RuntimeError(err[-200:])


def embed_file(src, dst, meta, ctx):
    title, desc, kws = meta["title_long"][:200], meta["description"], meta["keywords"]
    if Path(src).suffix.lower() in (".jpg", ".jpeg"):
        embed_jpeg(src, dst, title, desc, kws)
    elif core.kind_of(src) == "v":
        embed_video(src, dst, title, desc, kws, ctx)
    else:
        shutil.copy2(src, dst)
        raise ValueError("embed sirf JPG aur video ke liye (file copy ho gayi)")
