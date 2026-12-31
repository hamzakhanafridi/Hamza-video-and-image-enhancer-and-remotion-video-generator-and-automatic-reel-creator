"""
Hamza Enhancer - core engine v3 (no GUI).
 * Batch Real-ESRGAN AI upscale (one model load for many images, AI pass reused for every resolution)
 * Auto best-GPU detection, GPU video encoders (NVENC/QSV/AMF) with CPU fallback
 * Live progress per item + overall
 * Multi-provider / multi-key metadata engine, threaded, Adobe Stock / Shutterstock CSV + category + checks
"""
import base64, collections, csv, io, json, os, re, shutil, subprocess, sys, tempfile, threading, time, uuid
import urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from PIL import Image, ImageEnhance, ImageFilter, ImageOps

Image.MAX_IMAGE_PIXELS = None
VIDEO_EXT = {".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v", ".flv", ".wmv"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
ESR_READ = {".jpg", ".jpeg", ".png", ".webp"}
APP_VERSION = "17.0"
WIN = sys.platform == "win32"
NOFLAG = subprocess.CREATE_NO_WINDOW if WIN else 0

# (key, label, short-side target, folder)
RESOLUTIONS = [
    ("orig", "Original", None, "Original_Res"),
    ("hd", "HD 1080p", 1080, "HD_1080p"),
    ("2k", "2K 1440p", 1440, "2K_1440p"),
    ("4k", "4K 2160p", 2160, "4K_2160p"),
    ("8k", "8K 4320p", 4320, "8K_4320p"),
]

SPEED = {  # AI model, fixed x4?, x264 preset, denoise, intermediate image format
    "Turbo": {"model": "realesr-animevideov3", "fixed": False, "preset": "veryfast", "dn": False, "fmt": "jpg"},
    "Balanced": {"model": "realesrgan-x4plus-anime", "fixed": True, "preset": "fast", "dn": True, "fmt": "png"},
    "Max Quality": {"model": "realesrgan-x4plus", "fixed": True, "preset": "medium", "dn": True, "fmt": "png"},
}

ADOBE_CATEGORIES = {1: "Animals", 2: "Buildings and Architecture", 3: "Business", 4: "Drinks", 5: "The Environment",
                    6: "States of Mind", 7: "Food", 8: "Graphic Resources", 9: "Hobbies and Leisure", 10: "Industry",
                    11: "Landscapes", 12: "Lifestyle", 13: "People", 14: "Plants and Flowers", 15: "Culture and Religion",
                    16: "Science", 17: "Social Issues", 18: "Sports", 19: "Technology", 20: "Transport", 21: "Travel"}
SHUTTER_CATEGORIES = ["Abstract", "Animals/Wildlife", "Arts", "Backgrounds/Textures", "Beauty/Fashion", "Buildings/Landmarks",
                      "Business/Finance", "Education", "Food and drink", "Healthcare/Medical", "Holidays", "Industrial",
                      "Interiors", "Miscellaneous", "Nature", "Objects", "Parks/Outdoor", "People", "Religion", "Science",
                      "Signs/Symbols", "Sports/Recreation", "Technology", "Transportation", "Vintage"]
BANNED = ["nike", "adidas", "puma", "apple", "iphone", "ipad", "macbook", "google", "android", "facebook", "instagram", "whatsapp",
          "youtube", "tiktok", "twitter", "disney", "marvel", "pixar", "pokemon", "nintendo", "playstation", "xbox", "sony",
          "samsung", "microsoft", "windows", "amazon", "netflix", "coca cola", "coca-cola", "pepsi", "mcdonald", "starbucks",
          "tesla", "bmw", "mercedes", "ferrari", "lamborghini", "toyota", "honda", "ford", "audi", "lego", "barbie", "gucci",
          "louis vuitton", "chanel", "rolex", "ikea", "nasa", "photoshop", "canva", "chatgpt", "openai", "midjourney"]


# ------------------------------------------------------------------ tools / control
def app_dir():
    return Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent


def find_ffmpeg():
    c = app_dir() / ("ffmpeg.exe" if WIN else "ffmpeg")
    return str(c) if c.exists() else shutil.which("ffmpeg")


def find_esrgan():
    exe = "realesrgan-ncnn-vulkan.exe" if WIN else "realesrgan-ncnn-vulkan"
    for c in (app_dir() / "realesrgan" / exe, app_dir() / exe):
        if c.exists():
            return c
    return None


FFMPEG = find_ffmpeg()


class Cancelled(Exception):
    pass


class AllExhausted(Exception):
    pass


class Ctx:
    def __init__(self, log=print):
        self.log = log
        self.stop = threading.Event()
        self.procs = set()

    def kill(self):
        self.stop.set()
        for p in list(self.procs):
            try:
                if p.poll() is None:
                    p.kill()
            except Exception:
                pass

    def check(self):
        if self.stop.is_set():
            raise Cancelled()


def run_cmd(cmd, ctx, cwd=None, on_line=None, poll=None):
    ctx.check()
    p = subprocess.Popen([str(c) for c in cmd], cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, errors="replace", creationflags=NOFLAG)
    ctx.procs.add(p)
    tail = collections.deque(maxlen=30)

    def drain():
        for line in p.stdout:
            tail.append(line.rstrip())
            if on_line:
                try:
                    on_line(line)
                except Exception:
                    pass
    t = threading.Thread(target=drain, daemon=True)
    t.start()
    while p.poll() is None:
        time.sleep(0.25)
        if poll:
            try:
                poll()
            except Exception:
                pass
    t.join(3)
    ctx.procs.discard(p)
    if ctx.stop.is_set():
        raise Cancelled()
    return p.returncode, "\n".join(tail)


def probe(path):
    r = subprocess.run([FFMPEG, "-hide_banner", "-i", str(path)], capture_output=True, text=True, errors="replace", creationflags=NOFLAG)
    t = r.stderr
    m = re.search(r"Video:.*?,\s*(\d{2,5})x(\d{2,5})", t)
    if not m:
        raise RuntimeError("Video stream nahi mila / file corrupt hai")
    w, h = int(m.group(1)), int(m.group(2))
    rot = re.search(r"rotation of (-?\d+)", t)
    if rot and abs(int(float(rot.group(1)))) in (90, 270):
        w, h = h, w
    f = re.search(r"(\d+(?:\.\d+)?)\s*fps", t) or re.search(r"(\d+(?:\.\d+)?)\s*tbr", t)
    d = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", t)
    dur = int(d.group(1)) * 3600 + int(d.group(2)) * 60 + float(d.group(3)) if d else 0
    return {"w": w, "h": h, "fps": float(f.group(1)) if f else 30.0, "dur": dur, "audio": "Audio:" in t}


def kind_of(p):
    s = Path(p).suffix.lower()
    return "v" if s in VIDEO_EXT else ("i" if s in IMAGE_EXT else None)


def human(n):
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024:
            return f"{int(n)} B" if u == "B" else f"{n:.1f} {u}"
        n /= 1024
    return f"{n:.1f} PB"


def fmt_time(sec):
    sec = int(max(0, sec))
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def media_info(path):
    """Short text: '1920x1080' or '1920x1080 | 12s' (used by the queue)."""
    try:
        if kind_of(path) == "i":
            with Image.open(path) as im:
                return f"{im.width}x{im.height}"
        i = probe(path)
        return f"{i['w']}x{i['h']} | {i['dur']:.0f}s"
    except Exception:
        return "?"


def out_name(src, kind, label, mode, idx, force_jpg=False):
    src = Path(src)
    ext = ".mp4" if kind == "v" else (".png" if src.suffix.lower() == ".png" and not force_jpg else ".jpg")
    if mode == 1:
        return src.stem + ext
    if mode == 2:
        return f"{'Video' if kind == 'v' else 'Image'}_{idx}{ext}"
    return f"{src.stem}_ENHANCED_{label}{ext}"


# ------------------------------------------------------------------ GPU
def detect_gpu():
    """Benchmark Vulkan devices 0..3 with a tiny AI job, return best discrete GPU."""
    esr = find_esrgan()
    if not esr:
        return None
    tmp = Path(tempfile.mkdtemp(prefix="hamza_gpu_"))
    found = []
    try:
        Image.linear_gradient("L").resize((384, 384)).convert("RGB").save(tmp / "t.png")
        for gid in range(4):
            t0 = time.time()
            try:
                r = subprocess.run([str(esr), "-i", str(tmp / "t.png"), "-o", str(tmp / "o.png"), "-n", "realesr-animevideov3", "-s", "2",
                                    "-g", str(gid), "-m", str(esr.parent / "models")], capture_output=True, text=True, errors="replace",
                                   timeout=90, creationflags=NOFLAG, cwd=str(esr.parent))
            except Exception:
                break
            txt = (r.stderr or "") + (r.stdout or "")
            if r.returncode != 0 or not (tmp / "o.png").exists():
                break
            m = re.search(r"\[%d ([^\]]+)\]" % gid, txt)
            name = m.group(1).strip() if m else f"GPU {gid}"
            soft = bool(re.search(r"llvmpipe|swiftshader|basic render|software|cpu", name, re.I))
            disc = bool(re.search(r"nvidia|geforce|rtx|gtx|radeon|amd|arc", name, re.I))
            found.append({"id": gid, "name": name, "sec": time.time() - t0, "soft": soft, "disc": disc})
            (tmp / "o.png").unlink(missing_ok=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if not found:
        return None
    found.sort(key=lambda g: (g["soft"], not g["disc"], g["sec"]))
    best = dict(found[0]); best["all"] = found
    return best


# ------------------------------------------------------------------ hardware video encoders
_HW = {}


def hw_encoder(codec):
    """Return 'nvenc' | 'qsv' | 'amf' | None (cached)."""
    if codec in _HW:
        return _HW[codec]
    found = None
    for kind in ("nvenc", "qsv", "amf"):
        name = ("hevc_" if codec == "h265" else "h264_") + kind
        try:
            r = subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=black:s=640x360:d=0.2",
                                "-c:v", name, "-f", "null", "-"], capture_output=True, timeout=30, creationflags=NOFLAG)
            if r.returncode == 0:
                found = kind
                break
        except Exception:
            pass
    _HW[codec] = found
    return found


def enc_args(s, hw):
    crf = int(s.get("crf", 18))
    h265 = s.get("codec") == "h265"
    pre = SPEED[s.get("speed", "Turbo")]["preset"]
    if hw == "nvenc":
        a = ["-c:v", "hevc_nvenc" if h265 else "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", crf + (3 if h265 else 1), "-b:v", 0]
    elif hw == "qsv":
        a = ["-c:v", "hevc_qsv" if h265 else "h264_qsv", "-global_quality", crf + 2, "-preset", "medium"]
    elif hw == "amf":
        q = crf + (4 if h265 else 2)
        a = ["-c:v", "hevc_amf" if h265 else "h264_amf", "-quality", "quality", "-rc", "cqp", "-qp_i", q, "-qp_p", q]
    elif h265:
        a = ["-c:v", "libx265", "-preset", pre, "-crf", crf + 4]
    else:
        a = ["-c:v", "libx264", "-preset", pre, "-crf", crf]
    a += ["-pix_fmt", "yuv420p"]
    if h265:
        a += ["-tag:v", "hvc1"]
    return a


# ------------------------------------------------------------------ job progress
class Job:
    """Tracks per-item + overall progress. GUI supplies on_item(i, frac, text) and on_overall(frac, text)."""
    def __init__(self, items, on_item=None, on_overall=None, on_output=None):
        self.items = items
        self.n = len(items)
        self.frac = [0.0] * self.n
        self.w = [1.0] * self.n
        self.on_item, self.on_overall, self.on_output = on_item, on_overall, on_output
        self.lock = threading.Lock()
        self.t0 = time.time()
        self.last = 0.0

    def output(self, i, label, path):
        if self.on_output:
            self.on_output(i, label, str(path))

    def overall(self):
        tw = sum(self.w) or 1
        return sum(w * f for w, f in zip(self.w, self.frac)) / tw

    def set(self, i, frac=None, text=None, force=False):
        with self.lock:
            if frac is not None:
                self.frac[i] = max(0.0, min(1.0, frac))
            now = time.time()
            if not force and now - self.last < 0.2:
                return
            self.last = now
            o = self.overall()
        if self.on_item:
            self.on_item(i, self.frac[i], text)
        if self.on_overall:
            el = now - self.t0
            eta = el / o * (1 - o) if o > 0.01 else None
            self.on_overall(o, el, eta)


def _scale(w, h, H):
    short = min(w, h)
    if H is None or H == short:
        return None
    return f"scale=-2:{H}:flags=lanczos" if w >= h else f"scale={H}:-2:flags=lanczos"


def pick_k(need, s):
    if SPEED[s.get("speed", "Turbo")]["fixed"]:
        return 4
    eff = need * 0.72 if s.get("speed", "Turbo") == "Turbo" else need
    return 2 if eff <= 2.05 else 3 if eff <= 3.05 else 4


def esr_cmd(esr, src, dst, s, k, fmt):
    sp = SPEED[s.get("speed", "Turbo")]
    cmd = [esr, "-i", src, "-o", dst, "-n", sp["model"], "-s", k if not sp["fixed"] else 4, "-f", fmt,
           "-m", esr.parent / "models", "-j", "2:2:2"]
    if s.get("gpu") is not None:
        cmd += ["-g", s["gpu"]]
    return cmd


def save_jpg(img, path, q=95, cap_mb=None):
    path = Path(path)
    for quality in ([q, 92, 88, 84, 80, 75] if cap_mb else [q]):
        img.save(path, quality=quality, subsampling=0 if quality >= 90 else 2)
        if not cap_mb or path.stat().st_size <= cap_mb * 1024 * 1024:
            return


# ------------------------------------------------------------------ images (batch)
def _orient_size(p):
    with Image.open(p) as im:
        w, h = im.size
        if im.getexif().get(274, 1) in (5, 6, 7, 8):
            w, h = h, w
    return w, h


def _vibrance(img):
    h, s, v = img.convert("HSV").split()
    lut = [min(255, int(255 * ((i / 255) ** 0.86))) for i in range(256)]
    return Image.merge("HSV", (h, s.point(lut), v)).convert("RGB")


def _smart_sharpen(img, k):
    """Edge-masked unsharp: sharpens real edges, leaves flat areas/noise alone (no halos)."""
    sharp = img.filter(ImageFilter.UnsharpMask(radius=1.6, percent=int(115 * k), threshold=3))
    mask = img.convert("L").filter(ImageFilter.FIND_EDGES).filter(ImageFilter.GaussianBlur(1.4)).point(lambda v: min(255, v * 6))
    return Image.composite(sharp, img, mask)


def vip_pixels(img, ai):
    img = Image.blend(img, ImageOps.autocontrast(img, cutoff=0.2), 0.35)   # gentle auto tone
    img = _smart_sharpen(img, 0.7 if ai else 1.1)
    img = _vibrance(img)
    return ImageEnhance.Contrast(img).enhance(1.03)


def _finish_image(src, ai_path, out_path, H, s):
    img = Image.open(ai_path) if ai_path else ImageOps.exif_transpose(Image.open(src))
    img = img.convert("RGB")
    ai = bool(ai_path)
    if s.get("vip") and not ai and SPEED[s.get("speed", "Turbo")]["dn"]:
        img = img.filter(ImageFilter.MedianFilter(3))
    short = min(img.size)
    H = H or short
    if short != H:
        f = H / short
        img = img.resize((max(2, round(img.width * f)), max(2, round(img.height * f))), Image.LANCZOS)
    if s.get("vip"):
        img = vip_pixels(img, ai)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.suffix.lower() == ".png":
        img.save(out_path)
    else:
        save_jpg(img, out_path, 95, 44 if s.get("adobe") else None)


def _target_path(it, r, dest, mode, s):
    label = r[1].split()[0].upper() if r[2] else "ORIGINAL"
    return Path(dest) / r[3] / out_name(it["path"], "i", label, mode, it["seq"], s.get("adobe"))


def _exists(p):
    return p.exists() and p.stat().st_size > 0


def run_images(imgs, ress, s, dest, mode, job, ctx, esr):
    """One AI pass per image (reused for every resolution), then threaded finishing."""
    sp = SPEED[s.get("speed", "Turbo")]
    ai_res = [r for r in ress if r[2]]
    info, groups = {}, {}
    for it in imgs:
        i = it["idx"]
        if s.get("skip") and all(_exists(_target_path(it, r, dest, mode, s)) for r in ress):
            job.set(i, 1.0, "Skipped (already done)", force=True); it["failed"] = True
            for r in ress: job.output(i, r[1], _target_path(it, r, dest, mode, s))
            continue
        job.set(i, 0.0, "Reading...", force=True)
        try:
            w, h = _orient_size(it["path"])
        except Exception as e:
            job.set(i, 1.0, f"FAILED: {e}", force=True); it["failed"] = True; continue
        short = min(w, h)
        todo = [r for r in ai_res if not (s.get("skip") and _exists(_target_path(it, r, dest, mode, s)))]
        need = max((r[2] / short for r in todo), default=0)
        if esr and need > 1.05:
            groups.setdefault(pick_k(need, s), []).append(it)
    root = Path(dest) / ".hamza_tmp" / uuid.uuid4().hex[:8]
    ai_out = {}
    try:
        for k, its in groups.items():
            ctx.check()
            din, dout = root / f"in{k}", root / f"out{k}"
            din.mkdir(parents=True, exist_ok=True); dout.mkdir(parents=True, exist_ok=True)
            names = {}
            for n, it in enumerate(its):
                src = it["path"]; stem = f"{n:05d}"
                with Image.open(src) as im:
                    plain = im.mode == "RGB" and im.getexif().get(274, 1) == 1 and src.suffix.lower() in ESR_READ
                if plain:
                    shutil.copy2(src, din / (stem + src.suffix.lower()))
                else:
                    ImageOps.exif_transpose(Image.open(src)).convert("RGB").save(din / (stem + ".png"))
                names[stem] = it
                job.set(it["idx"], 0.02, f"AI queued x{k}", force=True)
            ctx.log(f"   AI upscale: {len(its)} image(s) x{k} | model {sp['model']} | GPU {s.get('gpu') if s.get('gpu') is not None else 'auto'}")
            seen = set()

            def poll():
                for p in list(dout.iterdir()):
                    if p.stem in names and p.stem not in seen and p.stat().st_size > 0:
                        seen.add(p.stem)
                        job.set(names[p.stem]["idx"], 0.80, "AI done", force=True)
                for stem, it in names.items():
                    if stem not in seen:
                        job.set(it["idx"], max(job.frac[it["idx"]], 0.05), f"AI upscaling x{k} ({len(seen)}/{len(names)})")
            rc, err = run_cmd(esr_cmd(esr, din, dout, s, k, sp["fmt"]), ctx, cwd=str(esr.parent), poll=poll)
            poll()
            for p in dout.iterdir():
                if p.stem in names:
                    ai_out[names[p.stem]["idx"]] = p
            if rc != 0 and len(seen) < len(names):
                ctx.log(f"   AI engine problem ({len(seen)}/{len(names)} done). GPU/Vulkan driver check karein. {err[-160:]}")
        work = [(it, r) for it in imgs if not it.get("failed") for r in ress if not (s.get("skip") and _exists(_target_path(it, r, dest, mode, s)))]
        total_per = collections.Counter(it["idx"] for it, _ in work)
        done = collections.Counter()

        def task(it, r):
            ctx.check()
            out = _target_path(it, r, dest, mode, s)
            _finish_image(it["path"], ai_out.get(it["idx"]), out, r[2], s)
            return out
        big = any((r[2] or 0) >= 4320 for r in ress)
        with ThreadPoolExecutor(max_workers=max(1, min(2 if big else 4, os.cpu_count() or 2))) as ex:
            futs = {ex.submit(task, it, r): (it, r) for it, r in work}
            for f in as_completed(futs):
                it, r = futs[f]; i = it["idx"]
                try:
                    out = f.result(); done[i] += 1
                    ctx.log(f"   Done: {Path(it['path']).name} -> {r[3]}/{out.name} ({human(Path(it['path']).stat().st_size)} -> {human(out.stat().st_size)})")
                    job.output(i, r[1], out)
                    base = 0.80 if i in ai_out else 0.05
                    job.set(i, base + (1 - base) * done[i] / total_per[i], f"Finishing {done[i]}/{total_per[i]}", force=done[i] == total_per[i])
                    if done[i] == total_per[i]:
                        job.set(i, 1.0, "Done", force=True)
                except Cancelled:
                    raise
                except Exception as e:
                    job.set(i, 1.0, f"FAILED: {e}", force=True); ctx.log(f"   FAILED {Path(it['path']).name}: {e}")
    finally:
        shutil.rmtree(root.parent, ignore_errors=True)


# ------------------------------------------------------------------ video
def _post(s, ai):
    if not s.get("vip"):
        return []
    return ["cas=0.45" if ai else "cas=0.7", "eq=saturation=1.12:contrast=1.04"]


def _prog_parser(dur, cb):
    def on_line(line):
        m = re.match(r"out_time_(?:us|ms)=(\d+)", line.strip())
        if m and dur:
            cb(min(int(m.group(1)) / 1e6 / dur, 1.0))
    return on_line


def _encode(cmd_in, vf, audio_args, out, s, dur, cb, ctx):
    base = [FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-progress", "pipe:1", "-nostats"]
    hw = hw_encoder(s.get("codec", "h264")) if s.get("hw", True) else None
    for attempt in ([hw] if hw else []) + [None]:
        cmd = base + cmd_in + (["-vf", ",".join(vf)] if vf else []) + audio_args + enc_args(s, attempt) + ["-movflags", "+faststart", out]
        rc, err = run_cmd(cmd, ctx, on_line=_prog_parser(dur, cb))
        if rc == 0:
            return attempt or "cpu"
        Path(out).unlink(missing_ok=True)
        if attempt:
            ctx.log(f"   GPU encoder ({attempt}) fail hua, CPU par dobara: {err[-120:]}")
    raise RuntimeError(err[-300:])


def run_video(it, ress, s, dest, mode, job, ctx, esr):
    i = it["idx"]; src = it["path"]
    info = probe(src)
    w, h, dur = info["w"], info["h"], info["dur"]; short = min(w, h)
    fps_t = int(s.get("fps", 0) or 0)
    fps_out = fps_t or round(info["fps"], 3) or 30
    sp = SPEED[s.get("speed", "Turbo")]
    targets = []
    for r in ress:
        label = r[1].split()[0].upper() if r[2] else "ORIGINAL"
        targets.append((r, Path(dest) / r[3] / out_name(src, "v", label, mode, it["seq"])))
    if s.get("skip"):
        for r, o in targets:
            if _exists(o): job.output(i, r[1], o)
        targets = [t for t in targets if not _exists(t[1])]
        if not targets:
            job.set(i, 1.0, "Skipped (already done)", force=True)
            return
    ai_t = [t for t in targets if esr and t[0][2] and t[0][2] > short * 1.05]
    audio = ["-an"] if s.get("mute") or not info["audio"] else None
    nT = len(targets); ai_share = 0.65 if ai_t else 0.0
    enc_share = (1 - ai_share) / nT; done_t = 0
    tmp = None
    try:
        k = frames = None
        if ai_t:
            need = max(t[0][2] for t in ai_t) / short
            k = pick_k(need, s)
            tmp = Path(dest) / ".hamza_tmp" / uuid.uuid4().hex[:8]
            fin, fout = tmp / "in", tmp / "out"
            fin.mkdir(parents=True); fout.mkdir()
            job.set(i, 0.0, "Extracting frames", force=True)
            rc, err = run_cmd([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-progress", "pipe:1", "-nostats", "-i", src,
                               "-vf", f"fps={fps_out}", "-q:v", 2, fin / "%08d.jpg"], ctx,
                              on_line=_prog_parser(dur, lambda f: job.set(i, f * 0.05, "Extracting frames")))
            frames = len(list(fin.glob("*.jpg")))
            if rc != 0 or frames == 0:
                raise RuntimeError("Frames extract nahi hue: " + err[-200:])
            ctx.log(f"   AI upscale: {frames} frames x{k} | model {sp['model']} | GPU {s.get('gpu') if s.get('gpu') is not None else 'auto'}")

            def poll():
                n = len(os.listdir(fout))
                job.set(i, 0.05 + 0.60 * min(n / frames, 1), f"AI upscaling {n}/{frames} frames")
            rc, err = run_cmd(esr_cmd(esr, fin, fout, s, k, "jpg"), ctx, cwd=str(esr.parent), poll=poll)
            n = len(list(fout.glob("*.jpg")))
            if rc != 0 or n < frames:
                raise RuntimeError(f"AI engine fail ({n}/{frames}). GPU/Vulkan driver check karein. {err[-160:]}")
        for r, out in targets:
            ctx.check(); H = r[2]
            Path(out).parent.mkdir(parents=True, exist_ok=True)
            cb = lambda f, d=done_t: job.set(i, ai_share + enc_share * (d + f), f"Encoding {r[1]} {int(f * 100)}%")
            aud = audio or ["-map", "0:a:0?" if not (ai_t and t_is_ai(ai_t, r)) else "1:a:0?", "-c:a", "aac", "-b:a", "192k"]
            if ai_t and t_is_ai(ai_t, r):
                vf = []
                sc = _scale(w * k, h * k, H)
                if sc:
                    vf.append(sc)
                vf += _post(s, True)
                cmd_in = ["-framerate", fps_out, "-i", fout / "%08d.jpg", "-i", src, "-map", "0:v:0"]
                if audio is None:
                    cmd_in += ["-shortest"]
                used = _encode(cmd_in, vf, aud, out, s, frames / fps_out, cb, ctx)
            else:
                vf = []
                if s.get("vip") and sp["dn"]:
                    vf.append("hqdn3d=1.2:1.2:5:5")
                sc = _scale(w, h, H)
                if sc:
                    vf.append(sc)
                if fps_t:
                    vf.append(f"fps={fps_t}")
                vf += _post(s, False)
                used = _encode(["-i", src, "-map", "0:v:0"], vf, aud, out, s, dur, cb, ctx)
            ctx.log(f"   Done: {Path(src).name} -> {r[3]}/{Path(out).name} ({human(Path(src).stat().st_size)} -> {human(Path(out).stat().st_size)}) [{used}]")
            job.output(i, r[1], out)
            done_t += 1
    finally:
        if tmp:
            shutil.rmtree(tmp.parent, ignore_errors=True)
    job.set(i, 1.0, "Done", force=True)


def t_is_ai(ai_t, r):
    return any(t[0] is r for t in ai_t)


def run_enhance(items, ress, s, dest, mode, job, ctx):
    esr = find_esrgan() if s.get("engine") == "esrgan" else None
    if s.get("engine") == "esrgan" and not esr:
        raise RuntimeError("Real-ESRGAN engine nahi mila (realesrgan folder software ke saath hona chahiye)")
    cnt = {"v": 0, "i": 0}
    dest = Path(dest).resolve()
    for n, it in enumerate(items):
        it["path"] = Path(it["path"]).resolve()
        it["idx"] = n; cnt[it["kind"]] += 1; it["seq"] = cnt[it["kind"]]
        job.w[n] = 6.0 if it["kind"] == "v" else 1.0 + 0.2 * len(ress)
    imgs = [it for it in items if it["kind"] == "i"]
    if imgs:
        run_images(imgs, ress, s, dest, mode, job, ctx, esr)
    for it in [x for x in items if x["kind"] == "v"]:
        ctx.check()
        try:
            run_video(it, ress, s, dest, mode, job, ctx, esr)
        except Cancelled:
            raise
        except Exception as e:
            job.set(it["idx"], 1.0, f"FAILED: {str(e)[:60]}", force=True); ctx.log(f"   FAILED {Path(it['path']).name}: {e}")


def mute_rename(src, out_path, ctx):
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if kind_of(src) == "i":
        shutil.copy2(src, out_path)
        return
    rc, err = run_cmd([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", src, "-map", "0:v?", "-map_metadata", "0",
                       "-c:v", "copy", "-an", out_path], ctx)
    if rc != 0:
        out_path.unlink(missing_ok=True)
        raise RuntimeError(err[-200:])


# ------------------------------------------------------------------ Adobe Stock checks
def adobe_check(path):
    """Returns (ok, [notes]). Based on Adobe Stock contributor guidelines - always verify on helpx.adobe.com."""
    path = Path(path); notes = []
    size_mb = path.stat().st_size / 1024 / 1024
    if kind_of(path) == "i":
        with Image.open(path) as im:
            w, h = im.size
        mp = w * h / 1e6
        if path.suffix.lower() not in (".jpg", ".jpeg"):
            notes.append("JPEG chahiye (is file ka format alag hai)")
        if mp < 4:
            notes.append(f"{mp:.1f} MP: kam az kam 4 MP chahiye")
        if mp > 100:
            notes.append(f"{mp:.0f} MP: 100 MP se zyada")
        if size_mb > 45:
            notes.append(f"{size_mb:.0f} MB: 45 MB se zyada")
        extra = f"{w}x{h} ({mp:.1f} MP, {size_mb:.1f} MB)"
    else:
        i = probe(path)
        if i["w"] < 1280 or i["h"] < 720:
            notes.append(f"{i['w']}x{i['h']}: kam az kam 1280x720 (HD) chahiye")
        if i["dur"] and (i["dur"] < 5 or i["dur"] > 60):
            notes.append(f"{i['dur']:.0f}s: clip 5-60 second honi chahiye")
        extra = f"{i['w']}x{i['h']}, {i['dur']:.0f}s, {i['fps']:.0f}fps, {size_mb:.0f} MB"
    return (not notes), (notes or ["OK"]), extra




# ------------------------------------------------------------------ previews / thumbnails
def frame_image(path, pos=0.3, width=720):
    """PIL image of a video frame at `pos` (0-1 of duration)."""
    info = probe(path)
    tmp = Path(tempfile.mkdtemp(prefix="hamza_fr_"))
    try:
        f = tmp / "f.jpg"
        subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{max(0.0, info['dur'] * pos):.2f}", "-i", str(path),
                        "-frames:v", "1", "-vf", f"scale={width}:-2", "-q:v", "3", str(f)], capture_output=True, creationflags=NOFLAG)
        if not f.exists():
            raise RuntimeError("frame nahi nikal saka")
        im = Image.open(f).convert("RGB"); im.load()
        return im
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def load_preview(path, max_side=1400):
    """Fast PIL preview of an image or video file (uses JPEG draft mode - no full decode of 8K files)."""
    if kind_of(path) == "v":
        return frame_image(path, 0.3, max_side)
    im = Image.open(path)
    try:
        im.draft("RGB", (max_side, max_side))
    except Exception:
        pass
    im = ImageOps.exif_transpose(im).convert("RGB")
    im.thumbnail((max_side, max_side))
    return im


def make_thumb(path, size=44):
    im = load_preview(path, 160)
    im.thumbnail((size * 2, size))
    return im
