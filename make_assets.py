import json
import os
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

NASKAH_PATH = Path("naskah.json")
OUT_DIR = Path("output")
RESOLVED_DIR = Path("work/resolved_assets")
IMG_EXTS = (".jpg", ".jpeg", ".png", ".webp")
TW, TH = 1280, 720


def load_font(bold=True, size=48):
    candidates = (
        [
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
        if bold
        else [
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for p in candidates:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def cover_resize(img, w=TW, h=TH):
    img = img.convert("RGB")
    iw, ih = img.size
    tr = w / h
    sr = iw / ih
    if sr > tr:
        nw = int(ih * tr)
        x0 = (iw - nw) // 2
        img = img.crop((x0, 0, x0 + nw, ih))
    elif sr < tr:
        nh = int(iw / tr)
        y0 = (ih - nh) // 2
        img = img.crop((0, y0, iw, y0 + nh))
    return img.resize((w, h), Image.Resampling.BICUBIC)


def crop_variant(img, variant_idx):
    base = cover_resize(img, TW, TH)
    v = variant_idx % 4
    if v == 0:
        return base
    if v == 1:
        box = (int(TW * 0.08), int(TH * 0.06), int(TW * 0.92), int(TH * 0.90))
    elif v == 2:
        box = (0, int(TH * 0.04), int(TW * 0.84), int(TH * 0.88))
    else:
        box = (int(TW * 0.16), int(TH * 0.04), TW, int(TH * 0.88))
    return base.crop(box).resize((TW, TH), Image.Resampling.BICUBIC)


def collect_bank_images():
    pool = []
    for root in (Path("bank"), Path("assets")):
        if not root.exists():
            continue
        for p in sorted(root.rglob("*")):
            if p.is_file() and p.suffix.lower() in IMG_EXTS and not p.name.startswith("auto_"):
                pool.append(p)
    return pool


def pick_from_bank(pool, tag, narration, last_path, used_count):
    if not pool:
        return None
    hay_tag = (tag or "").lower()
    nar_words = [w.strip(".,!?;:\"'").lower() for w in narration.split() if len(w) > 3]

    scored = []
    for p in pool:
        meta = str(p).lower()
        score = 0
        if hay_tag and hay_tag in meta:
            score += 5
        for w in nar_words:
            if w in meta:
                score += 1
        if p == last_path and len(pool) > 1:
            score -= 10
        score -= used_count.get(p, 0) * 0.7
        scored.append((score, p))

    scored.sort(key=lambda x: x[0], reverse=True)
    return scored[0][1]


def find_exact_shot_file(sid, suffix=""):
    for ext in IMG_EXTS:
        cand = Path("assets") / f"{sid}{suffix}{ext}"
        if cand.exists():
            return cand
    return None


def resolve_assets(naskah):
    RESOLVED_DIR.mkdir(parents=True, exist_ok=True)
    pool = collect_bank_images()
    print(f"[ASSET] Gambar tersedia di bank/assets: {len(pool)} file.")
    if not pool:
        return None

    used_count = {}
    last_path = None
    first_thumb_src = None

    for idx, s in enumerate(naskah["shots"]):
        sid = s["id"]
        tag = s.get("scene_tag", "")
        nar = s.get("narration", "")

        if "split" in s and isinstance(s["split"], dict):
            lp = find_exact_shot_file(sid, "_left")
            rp = find_exact_shot_file(sid, "_right")
            if not lp:
                lp = pick_from_bank(pool, tag, nar, last_path, used_count)
                if lp:
                    used_count[lp] = used_count.get(lp, 0) + 1
                    out_l = RESOLVED_DIR / f"{sid}_left.jpg"
                    crop_variant(Image.open(lp), idx).save(out_l, quality=92)
                    s["split"]["image_left"] = str(out_l)
                    last_path = lp
            if not rp:
                rp = pick_from_bank(pool, tag, nar, lp, used_count)
                if rp:
                    used_count[rp] = used_count.get(rp, 0) + 1
                    out_r = RESOLVED_DIR / f"{sid}_right.jpg"
                    crop_variant(Image.open(rp), idx + 1).save(out_r, quality=92)
                    s["split"]["image_right"] = str(out_r)
                    last_path = rp
            continue

        exact = find_exact_shot_file(sid)
        if exact:
            s["image"] = str(exact)
            if first_thumb_src is None:
                first_thumb_src = exact
            last_path = exact
            continue

        picked = pick_from_bank(pool, tag, nar, last_path, used_count)
        if picked:
            v_idx = used_count.get(picked, 0)
            used_count[picked] = v_idx + 1
            out_p = RESOLVED_DIR / f"{sid}.jpg"
            crop_variant(Image.open(picked), v_idx).save(out_p, quality=92)
            s["image"] = str(out_p)
            if first_thumb_src is None:
                first_thumb_src = out_p
            last_path = picked

    NASKAH_PATH.write_text(json.dumps(naskah, ensure_ascii=False, indent=2), encoding="utf-8")
    return first_thumb_src


def make_thumbnail(naskah, src_path):
    if src_path and Path(src_path).exists():
        img = cover_resize(Image.open(src_path), TW, TH).convert("RGBA")
    else:
        img = Image.new("RGBA", (TW, TH), (235, 214, 178, 255))
        bg = ImageDraw.Draw(img)
        for y in range(TH):
            t = y / TH
            r = int(244 * (1 - t * 0.25) + 146 * (t * 0.25))
            g = int(222 * (1 - t * 0.25) + 108 * (t * 0.25))
            b = int(174 * (1 - t * 0.25) + 66 * (t * 0.25))
            bg.line([(0, y), (TW, y)], fill=(r, g, b, 255))
        bg.ellipse([860, 120, 1140, 400], fill=(255, 240, 192, 235))
        bg.polygon([(0, TH), (0, 470), (420, 410), (880, 480), (TW, 420), (TW, TH)], fill=(122, 138, 102, 255))
        bg.rectangle([0, 560, TW, TH], fill=(166, 124, 78, 255))

    scrim = Image.new("RGBA", (TW, TH), (0, 0, 0, 0))
    sd = ImageDraw.Draw(scrim)
    for x in range(TW):
        if x < int(TW * 0.72):
            alpha = int(185 * (1.0 - (x / (TW * 0.72)) ** 1.4))
            sd.line([(x, 0), (x, TH)], fill=(18, 14, 10, alpha))
    img = Image.alpha_composite(img, scrim)
    draw = ImageDraw.Draw(img)

    f_wm = load_font(bold=True, size=34)
    draw.rectangle([42, 38, 49, 78], fill=(229, 57, 53, 255))
    draw.text((62, 39), naskah.get("watermark", "Mr.X"), font=f_wm, fill=(255, 255, 255, 255),
              stroke_width=2, stroke_fill=(0, 0, 0, 220))

    raw_head = naskah.get("thumbnail_text", "DIHINA, LALU BANGKIT").upper().split()
    lines = []
    cur = ""
    for w in raw_head:
        cand = f"{cur} {w}".strip()
        if len(cand) <= 13 or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    lines = lines[:3]

    f_big = load_font(bold=True, size=104 if len(lines) <= 2 else 88)
    y = 195 if len(lines) <= 2 else 160
    for ln in lines:
        draw.text((54, y + 6), ln, font=f_big, fill=(0, 0, 0, 200))
        draw.text((48, y), ln, font=f_big, fill=(255, 212, 0, 255),
                  stroke_width=8, stroke_fill=(0, 0, 0, 255))
        y += 116 if len(lines) <= 2 else 98

    sub = naskah.get("thumbnail_sub", "").strip()
    if sub:
        f_sub = load_font(bold=True, size=38)
        bbox = draw.textbbox((0, 0), sub, font=f_sub)
        sw = bbox[2] - bbox[0]
        sh = bbox[3] - bbox[1]
        draw.rounded_rectangle([48, y + 26, 48 + sw + 38, y + 26 + sh + 24],
                               radius=10, fill=(229, 57, 53, 240))
        draw.text((67, y + 36), sub, font=f_sub, fill=(255, 255, 255, 255))

    out_path = OUT_DIR / "thumbnail.jpg"
    img.convert("RGB").save(out_path, quality=94)
    print(f"[OK] Thumbnail selesai: {out_path}")


def fmt_mmss(sec):
    m = int(sec) // 60
    s = int(sec) % 60
    return f"{m:02d}:{s:02d}"


def build_metadata(naskah):
    chapters = []
    seen_acts = set()
    cursor = 0.0
    for s in naskah["shots"]:
        act_no = int(s.get("act", 1))
        if act_no not in seen_acts:
            seen_acts.add(act_no)
            chapters.append(f"{fmt_mmss(cursor)} {s.get('act_name', f'Babak {act_no}')}")
        cursor += float(s.get("duration", 6.5))

    hashtags_str = " ".join(naskah.get("hashtags", []))
    tags_str = ", ".join(naskah.get("tags", []))
    yt_desc = (
        f"{naskah.get('description', '')}\n\n"
        "CHAPTER (perkiraan waktu):\n"
        + "\n".join(chapters)
        + f"\n\n{naskah.get('question_cta', '')}\n\n"
        "Catatan: Cerita, tokoh, dan angka pada video ini bersifat fiksi untuk hiburan & inspirasi.\n\n"
        f"{hashtags_str}"
    )

    shorts_meta = []
    for sc in naskah.get("shorts", []):
        hook_flat = sc["hook"].replace("\n", " ").title()
        shorts_meta.append({
            "id": sc["id"],
            "angle": sc.get("angle", ""),
            "title": f"{hook_flat} | {naskah['watermark']} #Shorts",
            "caption": f"{hook_flat}. {sc.get('cta', '')} {hashtags_str} #shorts #reels #fyp",
        })

    meta = {
        "title": naskah["title"],
        "alt_titles": naskah.get("alt_titles", []),
        "description": yt_desc,
        "tags": naskah.get("tags", []),
        "hashtags": naskah.get("hashtags", []),
        "chapters": chapters,
        "shorts": shorts_meta,
    }
    (OUT_DIR / "metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "=== YOUTUBE VIDEO UTAMA (16:9) ===",
        f"Judul Utama : {naskah['title']}",
    ]
    for i, alt in enumerate(naskah.get("alt_titles", []), start=2):
        lines.append(f"Opsi Judul {i}: {alt}")
    lines += [
        "",
        "--- DESKRIPSI ---",
        yt_desc,
        "",
        f"--- TAGS ---\n{tags_str}",
        "",
        "=== 3 SHORTS / REELS / TIKTOK (9:16) ===",
    ]
    for sm in shorts_meta:
        lines += [
            f"\n[{sm['id']}] {sm['angle']}",
            f"Judul  : {sm['title']}",
            f"Caption: {sm['caption']}",
        ]
    (OUT_DIR / "metadata.txt").write_text("\n".join(lines), encoding="utf-8")
    print("[OK] metadata.txt & metadata.json selesai.")


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    naskah = json.loads(NASKAH_PATH.read_text(encoding="utf-8"))
    thumb_src = resolve_assets(naskah)
    make_thumbnail(naskah, thumb_src)
    build_metadata(naskah)


if __name__ == "__main__":
    main()
