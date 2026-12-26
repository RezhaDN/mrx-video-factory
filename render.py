import asyncio
import json
import os
import subprocess
import time
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

W, H = 1280, 720
FPS = 25
XFADE_DUR = 0.7
FADE_OUT_DUR = 0.5
FADE_IN_DUR = 0.4
MIN_SHOT_DUR = 4.5
IMG_EXTS = (".png", ".jpg", ".jpeg", ".webp")

WORK_DIR = Path("work")
OUT_DIR = Path("output")


def run(cmd):
    print("CMD:", " ".join(str(x) for x in cmd))
    res = subprocess.run(cmd, check=False, text=True, capture_output=True)
    if res.returncode != 0:
        print("STDERR:", res.stderr[-1500:])
        raise RuntimeError(f"Command failed ({res.returncode}): {cmd[0]}")
    return res


def probe_duration(path):
    res = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        capture_output=True, text=True, check=True,
    )
    return float(res.stdout.strip())


def load_font(bold=True, size=32):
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


def fmt_id(n):
    return f"{int(round(n)):,}".replace(",", ".")


def find_image(raw_path):
    if not raw_path:
        return None
    p = Path(raw_path)
    if p.exists():
        return p
    stem = p.stem
    parent = p.parent if str(p.parent) != "." else Path("assets")
    for folder in (parent, Path("assets"), Path(".")):
        for ext in IMG_EXTS:
            cand = folder / f"{stem}{ext}"
            if cand.exists():
                return cand
    return None


def make_placeholder(idx, split=False):
    palettes = [
        ((244, 229, 198), (196, 154, 108), (120, 146, 110)),
        ((238, 221, 191), (176, 134, 92), (105, 132, 98)),
        ((247, 234, 206), (206, 165, 120), (132, 155, 118)),
        ((230, 214, 185), (162, 122, 86), (98, 125, 96)),
    ]
    img = Image.new("RGB", (W, H), (242, 226, 196))
    draw = ImageDraw.Draw(img)

    def paint_scene(x0, x1, sky, mid, hill, sun_x):
        for y in range(H):
            t = y / H
            r = int(sky[0] * (1 - t * 0.14) + mid[0] * (t * 0.14))
            g = int(sky[1] * (1 - t * 0.14) + mid[1] * (t * 0.14))
            b = int(sky[2] * (1 - t * 0.14) + mid[2] * (t * 0.14))
            draw.line([(x0, y), (x1, y)], fill=(r, g, b))
        draw.ellipse([sun_x - 58, 110, sun_x + 58, 226], fill=(255, 240, 196))
        draw.polygon([(x0, H), (x0, 440), (x0 + (x1 - x0) // 3, 395),
                      (x0 + 2 * (x1 - x0) // 3, 455), (x1, 415), (x1, H)], fill=hill)
        draw.rectangle([x0, 520, x1, H], fill=mid)

    sky, mid, hill = palettes[idx % len(palettes)]
    if split:
        paint_scene(0, W // 2, (248, 228, 178), (186, 138, 76), (138, 146, 98), W // 4)
        paint_scene(W // 2, W, (186, 206, 222), (96, 116, 134), (82, 102, 112), 3 * W // 4)
    else:
        paint_scene(0, W, sky, mid, hill, 300 + (idx * 170) % 680)
    return img


def cover_resize(img, tw, th):
    img = img.convert("RGB")
    iw, ih = img.size
    target_ratio = tw / th
    src_ratio = iw / ih
    if src_ratio > target_ratio:
        nw = int(ih * target_ratio)
        left = (iw - nw) // 2
        img = img.crop((left, 0, left + nw, ih))
    elif src_ratio < target_ratio:
        nh = int(iw / target_ratio)
        top = (ih - nh) // 2
        img = img.crop((0, top, iw, top + nh))
    return img.resize((tw, th), Image.Resampling.BICUBIC)


def draw_divider(img, style="solid"):
    draw = ImageDraw.Draw(img)
    cx = W // 2
    if style == "dashed":
        for y in range(0, H, 36):
            draw.rectangle([cx - 3, y, cx + 3, min(H, y + 22)], fill=(35, 35, 35))
            draw.rectangle([cx - 2, y, cx + 2, min(H, y + 22)], fill=(255, 248, 231))
    else:
        draw.rectangle([cx - 3, 0, cx + 3, H], fill=(35, 35, 35))
        draw.rectangle([cx - 2, 0, cx + 2, H], fill=(255, 248, 231))
    return img


def load_shot_image(shot, idx):
    split = shot.get("split")
    if split:
        lp = find_image(split.get("image_left"))
        rp = find_image(split.get("image_right"))
        if lp and rp:
            canvas = Image.new("RGB", (W, H))
            canvas.paste(cover_resize(Image.open(lp), W // 2, H), (0, 0))
            canvas.paste(cover_resize(Image.open(rp), W // 2, H), (W // 2, 0))
            print(f"[IMG] {shot['id']}: split ({lp.name} | {rp.name})")
        else:
            canvas = make_placeholder(idx, split=True)
            print(f"[IMG] {shot['id']}: placeholder split-screen")
        return draw_divider(canvas, split.get("divider", "solid"))

    p = find_image(shot.get("image"))
    if p:
        print(f"[IMG] {shot['id']}: {p}")
        return cover_resize(Image.open(p), W, H)
    print(f"[IMG] {shot['id']}: placeholder (unggah {shot.get('image')} nanti)")
    return make_placeholder(idx, split=False)


def apply_ken_burns(img, motion, progress, is_split=False):
    p = max(0.0, min(1.0, progress))
    if is_split and motion in ("pan_left", "pan_right"):
        motion = "zoom_in"
    if motion == "zoom_in":
        zoom = 1.00 + 0.08 * p
        cw, ch = W / zoom, H / zoom
        x0, y0 = (W - cw) / 2.0, (H - ch) / 2.0
    elif motion == "zoom_out":
        zoom = 1.08 - 0.08 * p
        cw, ch = W / zoom, H / zoom
        x0, y0 = (W - cw) / 2.0, (H - ch) / 2.0
    elif motion == "pan_left":
        zoom = 1.08
        cw, ch = W / zoom, H / zoom
        x0 = (W - cw) * (1.0 - p)
        y0 = (H - ch) / 2.0
    elif motion == "pan_right":
        zoom = 1.08
        cw, ch = W / zoom, H / zoom
        x0 = (W - cw) * p
        y0 = (H - ch) / 2.0
    else:
        zoom = 1.00 + 0.05 * p
        cw, ch = W / zoom, H / zoom
        x0, y0 = (W - cw) / 2.0, (H - ch) / 2.0

    return img.resize((W, H), Image.Resampling.BILINEAR, box=(x0, y0, x0 + cw, y0 + ch))


async def _edge_tts_save(text, voice, rate, out_mp3):
    import edge_tts
    comm = edge_tts.Communicate(text=text, voice=voice, rate=rate)
    await comm.save(str(out_mp3))


def prepare_audio(shots, cfg, use_tts):
    audio_dir = WORK_DIR / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    voice = cfg.get("voice", "id-ID-ArdiNeural")
    rate = cfg.get("voice_rate", "-4%")

    tts_ok = use_tts
    concat_lines = []
    timings = []
    cursor = 0.0

    for i, shot in enumerate(shots):
        sid = shot["id"]
        text = shot.get("narration", "").strip()
        pause = 0.90 if shot.get("transition_out") == "fade_to_black" else 0.40
        if i == len(shots) - 1:
            pause = 1.00
        raw_mp3 = audio_dir / f"{sid}.mp3"
        shot_wav = audio_dir / f"{sid}.wav"
        audio_dur = 0.0
        generated = False

        if tts_ok and text:
            for attempt in range(2):
                try:
                    asyncio.run(_edge_tts_save(text, voice, rate, raw_mp3))
                    if raw_mp3.exists() and raw_mp3.stat().st_size > 500:
                        audio_dur = probe_duration(raw_mp3)
                        generated = True
                        break
                except Exception as exc:
                    print(f"[TTS WARN] {sid} attempt {attempt + 1}: {exc}")
                    time.sleep(2)
            if not generated:
                print(f"[TTS WARN] Gagal membuat VO untuk {sid}, beralih ke audio hening.")
                tts_ok = False

        if generated:
            shot_dur = max(MIN_SHOT_DUR, audio_dur + pause)
            run([
                "ffmpeg", "-y", "-i", str(raw_mp3),
                "-af", f"apad=pad_dur={max(0.1, shot_dur - audio_dur):.3f}",
                "-t", f"{shot_dur:.3f}",
                "-ar", "44100", "-ac", "1", "-c:a", "pcm_s16le",
                str(shot_wav),
            ])
        else:
            shot_dur = float(shot.get("duration", 6.5))
            audio_dur = max(1.0, shot_dur - pause)
            run([
                "ffmpeg", "-y",
                "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
                "-t", f"{shot_dur:.3f}",
                "-c:a", "pcm_s16le",
                str(shot_wav),
            ])

        concat_lines.append(f"file '{shot_wav.resolve()}'")
        timings.append({
            "start": cursor,
            "end": cursor + shot_dur,
            "duration": shot_dur,
            "audio_dur": audio_dur,
            "chunks": build_subtitle_chunks(text, audio_dur),
        })
        cursor += shot_dur

    concat_txt = audio_dir / "concat.txt"
    concat_txt.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")

    vo_raw = WORK_DIR / "vo_raw.wav"
    vo_polished = WORK_DIR / "vo_polished.wav"
    run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0",
        "-i", str(concat_txt), "-c", "copy", str(vo_raw),
    ])

    if tts_ok:
        run([
            "ffmpeg", "-y", "-i", str(vo_raw),
            "-af",
            "highpass=f=80,"
            "equalizer=f=220:width_type=o:width=1.2:g=2,"
            "acompressor=threshold=-18dB:ratio=3:attack=10:release=120,"
            "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-ar", "44100", "-ac", "1", "-c:a", "pcm_s16le",
            str(vo_polished),
        ])
    else:
        run(["ffmpeg", "-y", "-i", str(vo_raw), "-c", "copy", str(vo_polished)])

    return vo_polished, timings, cursor


def build_subtitle_chunks(text, audio_dur):
    words = text.split()
    if not words:
        return []
    groups = []
    i = 0
    while i < len(words):
        rem = len(words) - i
        if rem == 4:
            take = 2
        elif rem <= 3:
            take = rem
        elif len(" ".join(words[i:i + 3])) > 22:
            take = 2
        else:
            take = 3
        groups.append(" ".join(words[i:i + take]))
        i += take

    total_chars = sum(max(1, len(g)) for g in groups)
    t_start = 0.12
    span = max(0.5, audio_dur - 0.18)
    chunks = []
    cur = t_start
    for g in groups:
        dur = span * (max(1, len(g)) / total_chars)
        chunks.append((cur, cur + dur, g))
        cur += dur
    return chunks


def draw_text_centered(draw, text, cx, y, font, fill, stroke_w=0, stroke_fill=(0, 0, 0, 255), shadow=False):
    bbox = draw.textbbox((0, 0), text, font=font, stroke_width=stroke_w)
    tw = bbox[2] - bbox[0]
    x = int(cx - tw / 2)
    if shadow:
        draw.text((x + 3, y + 3), text, font=font, fill=(0, 0, 0, 180))
    draw.text((x, y), text, font=font, fill=fill, stroke_width=stroke_w, stroke_fill=stroke_fill)
    return bbox[3] - bbox[1]


def draw_callout(draw, text, font):
    lines = [ln.strip() for ln in text.upper().split("\n") if ln.strip()][:2]
    y = 38
    for ln in lines:
        lh = draw_text_centered(
            draw, ln, W // 2, y, font,
            fill=(255, 212, 0, 255),
            stroke_w=5,
            stroke_fill=(0, 0, 0, 255),
            shadow=True,
        )
        y += lh + 10


def draw_counter(draw, info, local_t, shot_dur, f_label, f_num):
    label = info.get("label", "").upper()
    prefix = info.get("prefix", "")
    suffix = info.get("suffix", "")
    start_val = float(info.get("start_val", 0))
    end_val = float(info.get("end_val", 100))
    u = max(0.0, min(1.0, (local_t - 0.25) / max(0.8, shot_dur * 0.65)))
    eased = 1.0 - (1.0 - u) ** 3
    val = start_val + (end_val - start_val) * eased
    val_str = f"{prefix}{fmt_id(val)}{suffix}"
    final_str = f"{prefix}{fmt_id(end_val)}{suffix}"

    b_lab = draw.textbbox((0, 0), label, font=f_label)
    b_val = draw.textbbox((0, 0), final_str, font=f_num)
    bw = max(400, (b_lab[2] - b_lab[0]) + 64, (b_val[2] - b_val[0]) + 72)
    bh = 88
    x1 = (W - bw) // 2
    y2 = H - 102
    y1 = y2 - bh

    draw.rounded_rectangle([x1, y1, x1 + bw, y2], radius=12,
                           fill=(16, 18, 24, 215), outline=(255, 255, 255, 50), width=1)
    draw_text_centered(draw, label, W // 2, y1 + 10, f_label, (255, 255, 255, 240))
    draw_text_centered(draw, val_str, W // 2, y1 + 34, f_num, (255, 212, 0, 255), stroke_w=1)


def draw_bar_chart(draw, info, local_t, shot_dur, f_title, f_label):
    bars = info.get("bars", [])[:2]
    if not bars:
        return
    title = info.get("title", "").upper()
    max_val = max(float(b.get("value", 1)) for b in bars) or 1.0
    u = max(0.0, min(1.0, (local_t - 0.25) / max(0.8, shot_dur * 0.60)))
    eased = 1.0 - (1.0 - u) ** 3

    bw = 660
    bh = 122
    x1 = (W - bw) // 2
    y2 = H - 102
    y1 = y2 - bh
    draw.rounded_rectangle([x1, y1, x1 + bw, y2], radius=12,
                           fill=(16, 18, 24, 215), outline=(255, 255, 255, 50), width=1)
    if title:
        draw_text_centered(draw, title, W // 2, y1 + 10, f_title, (255, 255, 255, 240))

    row_y = y1 + 42
    bar_x = x1 + 135
    bar_max_w = 340
    for b in bars:
        lbl = b.get("label", "").upper()
        val = float(b.get("value", 0))
        disp = b.get("display", fmt_id(val))
        color = (76, 175, 80, 255) if b.get("color") == "green" else (255, 212, 0, 255)

        draw.text((x1 + 24, row_y + 4), lbl, font=f_label, fill=(240, 240, 240, 255))
        draw.rounded_rectangle([bar_x, row_y + 4, bar_x + bar_max_w, row_y + 24],
                               radius=6, fill=(255, 255, 255, 42))
        fill_w = max(8, int(bar_max_w * (val / max_val) * eased))
        draw.rounded_rectangle([bar_x, row_y + 4, bar_x + fill_w, row_y + 24],
                               radius=6, fill=color)
        draw.text((bar_x + bar_max_w + 18, row_y + 4), disp, font=f_label, fill=color)
        row_y += 38


def draw_watermark(draw, text, t, total_dur, font):
    alpha = 1.0
    slide_x = 0.0
    if t < 0.8:
        u = max(0.0, t / 0.8)
        eased = 1.0 - (1.0 - u) ** 3
        alpha = eased
        slide_x = -24.0 * (1.0 - eased)
    elif t > total_dur - 0.5:
        alpha = max(0.0, (total_dur - t) / 0.5)

    a_int = int(255 * alpha)
    x = int(28 + slide_x)
    y = 26
    draw.rectangle([x, y, x + 4, y + 26], fill=(229, 57, 53, a_int))
    draw.text((x + 12, y + 1), text, font=font, fill=(255, 255, 255, a_int),
              stroke_width=1, stroke_fill=(0, 0, 0, int(180 * alpha)))


def build_short_overlay(short_cfg, watermark, out_png):
    sw, sh = 720, 1280
    img = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    f_wm = load_font(bold=True, size=24)
    f_hook = load_font(bold=True, size=42)
    f_cta = load_font(bold=True, size=25)

    draw.rectangle([40, 88, 45, 118], fill=(229, 57, 53, 255))
    draw.text((54, 90), watermark, font=f_wm, fill=(255, 255, 255, 255),
              stroke_width=1, stroke_fill=(0, 0, 0, 200))

    hook_lines = [ln.strip() for ln in short_cfg.get("hook", "").upper().split("\n") if ln.strip()][:3]
    total_h = len(hook_lines) * 56
    y = max(180, 395 - total_h)
    for ln in hook_lines:
        draw_text_centered(
            draw, ln, sw // 2, y, f_hook,
            fill=(255, 212, 0, 255),
            stroke_w=6,
            stroke_fill=(0, 0, 0, 255),
            shadow=True,
        )
        y += 56

    cta = short_cfg.get("cta", "Tonton cerita penuh di kanal Mr.X")
    draw_text_centered(
        draw, cta, sw // 2, 920, f_cta,
        fill=(255, 255, 255, 245),
        stroke_w=2,
        stroke_fill=(0, 0, 0, 220),
    )
    img.save(out_png)


def main():
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    cfg = json.loads(Path("naskah.json").read_text(encoding="utf-8"))
    watermark = cfg.get("watermark", "Mr.X")
    shots = cfg["shots"]
    use_tts = os.environ.get("USE_TTS", "true").lower() != "false"

    print(f"Memuat {len(shots)} shot...")
    images = [load_shot_image(s, i) for i, s in enumerate(shots)]

    print("Menyiapkan audio...")
    vo_wav, timings, total_dur = prepare_audio(shots, cfg, use_tts)
    print(f"Total durasi video: {total_dur:.2f} detik")

    spans = []
    for i, s in enumerate(shots):
        has_tail = (i < len(shots) - 1) and (s.get("transition_out", "crossfade") == "crossfade")
        spans.append(timings[i]["duration"] + (XFADE_DUR if has_tail else 0.0))

    f_wm = load_font(bold=True, size=22)
    f_callout = load_font(bold=True, size=38)
    f_sub = load_font(bold=False, size=27)
    f_lab = load_font(bold=True, size=18)
    f_num = load_font(bold=True, size=40)
    f_bar_title = load_font(bold=True, size=19)
    f_bar_lab = load_font(bold=True, size=18)

    out_mp4 = OUT_DIR / "utama_16x9.mp4"
    ffmpeg_cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
        "-i", "-",
        "-i", str(vo_wav),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k",
        "-shortest", "-movflags", "+faststart",
        str(out_mp4),
    ]
    proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE)
    black_frame = Image.new("RGB", (W, H), (0, 0, 0))
    total_frames = int(round(total_dur * FPS))
    cur_idx = 0

    for f in range(total_frames):
        t = f / FPS
        while cur_idx < len(shots) - 1 and t >= timings[cur_idx]["end"]:
            cur_idx += 1

        shot = shots[cur_idx]
        tm = timings[cur_idx]
        local_t = t - tm["start"]
        is_split = bool(shot.get("split"))

        curr_img = apply_ken_burns(
            images[cur_idx],
            shot.get("motion", "zoom_in"),
            local_t / max(0.01, spans[cur_idx]),
            is_split=is_split,
        )

        prev_trans = shots[cur_idx - 1].get("transition_out", "crossfade") if cur_idx > 0 else None
        curr_trans = shot.get("transition_out", "crossfade")

        if cur_idx > 0 and prev_trans == "crossfade" and local_t < XFADE_DUR:
            prev_local_t = timings[cur_idx - 1]["duration"] + local_t
            prev_img = apply_ken_burns(
                images[cur_idx - 1],
                shots[cur_idx - 1].get("motion", "zoom_in"),
                prev_local_t / max(0.01, spans[cur_idx - 1]),
                is_split=bool(shots[cur_idx - 1].get("split")),
            )
            frame_rgb = Image.blend(prev_img, curr_img, local_t / XFADE_DUR)
        elif cur_idx > 0 and prev_trans == "fade_to_black" and local_t < FADE_IN_DUR:
            frame_rgb = Image.blend(black_frame, curr_img, local_t / FADE_IN_DUR)
        else:
            frame_rgb = curr_img

        if curr_trans == "fade_to_black" and local_t > tm["duration"] - FADE_OUT_DUR:
            fade = max(0.0, (tm["duration"] - local_t) / FADE_OUT_DUR)
            frame_rgb = Image.blend(black_frame, frame_rgb, fade)
        elif cur_idx == len(shots) - 1 and local_t > tm["duration"] - 0.8:
            fade = max(0.0, (tm["duration"] - local_t) / 0.8)
            frame_rgb = Image.blend(black_frame, frame_rgb, fade)

        overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        odraw = ImageDraw.Draw(overlay)

        callout = shot.get("callout")
        if callout:
            cs = float(shot.get("callout_start", 0.35))
            ce = float(shot.get("callout_end", tm["duration"] - 0.35))
            if cs <= local_t <= ce:
                draw_callout(odraw, callout, f_callout)

        info = shot.get("infographic")
        if info and 0.15 <= local_t <= tm["duration"] - 0.15:
            if info.get("type") == "counter":
                draw_counter(odraw, info, local_t, tm["duration"], f_lab, f_num)
            elif info.get("type") == "bar_chart":
                draw_bar_chart(odraw, info, local_t, tm["duration"], f_bar_title, f_bar_lab)

        for cs, ce, chunk_txt in tm["chunks"]:
            if cs <= local_t < ce:
                draw_text_centered(
                    odraw, chunk_txt, W // 2, H - 62, f_sub,
                    fill=(255, 255, 255, 255),
                    stroke_w=2,
                    stroke_fill=(0, 0, 0, 255),
                )
                break

        draw_watermark(odraw, watermark, t, total_dur, f_wm)

        composed = Image.alpha_composite(frame_rgb.convert("RGBA"), overlay).convert("RGB")
        proc.stdin.write(composed.tobytes())

    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("FFmpeg render utama gagal.")
    print(f"[OK] Video utama selesai: {out_mp4}")

    shot_map = {s["id"]: (timings[i]["start"], timings[i]["end"]) for i, s in enumerate(shots)}
    for sc in cfg.get("shorts", []):
        sid = sc["id"]
        s_start = shot_map[sc["start_shot"]][0]
        s_end = shot_map[sc["end_shot"]][1]
        s_dur = max(1.0, s_end - s_start)
        ov_png = WORK_DIR / f"{sid}_overlay.png"
        build_short_overlay(sc, watermark, ov_png)
        short_mp4 = OUT_DIR / f"{sid}.mp4"
        run([
            "ffmpeg", "-y",
            "-ss", f"{s_start:.3f}", "-t", f"{s_dur:.3f}",
            "-i", str(out_mp4),
            "-i", str(ov_png),
            "-filter_complex",
            "[0:v]split=2[bg][fg];"
            "[bg]scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,"
            "boxblur=20:3,eq=brightness=-0.18:saturation=0.85[bg2];"
            "[fg]scale=720:405[fg2];"
            "[bg2][fg2]overlay=0:437[base];"
            "[base][1:v]overlay=0:0,setsar=1,format=yuv420p[out]",
            "-map", "[out]", "-map", "0:a",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
            "-c:a", "aac", "-b:a", "128k",
            "-movflags", "+faststart",
            str(short_mp4),
        ])
        print(f"[OK] Short selesai: {short_mp4}")


if __name__ == "__main__":
    main()
