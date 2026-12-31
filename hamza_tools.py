"""Toolbox helpers: image convert/resize/compress, video split, frames, duplicate finder, metadata strip."""
import io, shutil
from pathlib import Path
from PIL import Image, ImageOps

import hamza_core as core


def img_convert(src, dst, fmt="JPG", max_side=0, quality=92, target_mb=0, strip=True, srgb=True):
    img = ImageOps.exif_transpose(Image.open(src))
    if srgb and img.info.get("icc_profile"):
        try:
            from PIL import ImageCms
            img = ImageCms.profileToProfile(img, ImageCms.ImageCmsProfile(io.BytesIO(img.info["icc_profile"])), ImageCms.createProfile("sRGB"), outputMode="RGB")
        except Exception:
            pass
    img = img.convert("RGB")
    if max_side and max(img.size) > max_side:
        f = max_side / max(img.size)
        img = img.resize((round(img.width * f), round(img.height * f)), Image.LANCZOS)
    dst = Path(dst).with_suffix({"JPG": ".jpg", "PNG": ".png", "WEBP": ".webp"}[fmt])
    dst.parent.mkdir(parents=True, exist_ok=True)
    q = int(quality)
    while True:
        if fmt == "PNG":
            img.save(dst, optimize=True)
        else:
            img.save(dst, "JPEG" if fmt == "JPG" else "WEBP", quality=q, **({"subsampling": 0} if fmt == "JPG" and q >= 90 else {}))
        if not target_mb or fmt == "PNG" or dst.stat().st_size <= target_mb * 1024 * 1024:
            break
        if q > 60:
            q -= 6
        else:
            img = img.resize((int(img.width * 0.9), int(img.height * 0.9)), Image.LANCZOS)
    return dst


def video_split(src, out_dir, seg, exact, ctx):
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(src).stem
    pat = out_dir / f"{stem}_part%03d.mp4"
    base = [core.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", src, "-map", "0:v:0", "-map", "0:a?"]
    if exact:
        cmd = base + ["-c:v", "libx264", "-preset", "veryfast", "-crf", 18, "-c:a", "aac", "-force_key_frames", f"expr:gte(t,n_forced*{seg})"]
    else:
        cmd = base + ["-c", "copy"]
    cmd += ["-f", "segment", "-segment_time", seg, "-reset_timestamps", 1, pat]
    rc, err = core.run_cmd(cmd, ctx)
    if rc != 0:
        raise RuntimeError(err[-200:])
    return sorted(out_dir.glob(f"{stem}_part*.mp4"))


def extract_frames(src, out_dir, n=3):
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    outs = []
    for k in range(n):
        pos = (k + 0.5) / n
        im = core.frame_image(src, pos, 1920)
        p = out_dir / f"{Path(src).stem}_frame{k + 1}.jpg"
        im.save(p, quality=95); outs.append(p)
    return outs


def strip_meta(src, dst, ctx):
    dst = Path(dst); dst.parent.mkdir(parents=True, exist_ok=True)
    if core.kind_of(src) == "i":
        img = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
        clean = Image.new("RGB", img.size); clean.paste(img)
        if dst.suffix.lower() == ".png":
            clean.save(dst)
        else:
            clean.save(dst, quality=95, subsampling=0)
    else:
        rc, err = core.run_cmd([core.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", src, "-map", "0", "-map_metadata", -1, "-c", "copy", dst], ctx)
        if rc != 0:
            raise RuntimeError(err[-200:])


def dhash(path):
    im = core.load_preview(path, 256).convert("L").resize((9, 8), Image.LANCZOS)
    px = list(im.getdata())
    bits = 0
    for r in range(8):
        for c in range(8):
            bits = (bits << 1) | (px[r * 9 + c] > px[r * 9 + c + 1])
    return bits


def group_duplicates(hashes, thr=6):
    """hashes: {key: int}. Returns list of groups (lists of keys) of near-duplicates."""
    keys, groups, used = list(hashes), [], set()
    for i, a in enumerate(keys):
        if a in used:
            continue
        g = [a]
        for b in keys[i + 1:]:
            if b not in used and bin(hashes[a] ^ hashes[b]).count("1") <= thr:
                g.append(b); used.add(b)
        if len(g) > 1:
            used.add(a); groups.append(g)
    return groups
