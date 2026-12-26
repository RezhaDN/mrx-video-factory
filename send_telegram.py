import html
import json
import os
import subprocess
from pathlib import Path
import requests

OUT_DIR = Path("output")
WORK_DIR = Path("work")
MAX_TG_MB = 48.0

TG_TOKEN = os.environ.get("TG_BOT_TOKEN", "").strip()
TG_CHAT_ID = os.environ.get("TG_CHAT_ID", "").strip()
GH_REPO = os.environ.get("GITHUB_REPOSITORY", "RezhaDN/mrx-video-factory").strip()
GH_RUN_ID = os.environ.get("GITHUB_RUN_ID", "").strip()


def probe_duration(path):
    try:
        res = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                str(path),
            ],
            capture_output=True, text=True, check=True,
        )
        return int(round(float(res.stdout.strip())))
    except Exception:
        return None


def file_mb(path):
    return path.stat().st_size / (1024 * 1024)


def tg_call(method, data=None, files=None, timeout=180):
    url = f"https://api.telegram.org/bot{TG_TOKEN}/{method}"
    try:
        resp = requests.post(url, data=data, files=files, timeout=timeout)
        body = resp.json()
    except Exception as exc:
        print(f"[TG WARN] {method} error: {type(exc).__name__}")
        return None
    if not body.get("ok"):
        print(f"[TG WARN] {method} gagal: {body.get('description', 'unknown')}")
        return None
    return body.get("result")


def compress_preview(src, dst):
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-i", str(src),
        "-vf", "scale=854:480",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "30",
        "-c:a", "aac", "-b:a", "64k",
        "-movflags", "+faststart",
        str(dst),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    return res.returncode == 0 and dst.exists()


def send_video_safe(video_path, caption, allow_compress=False):
    if not video_path.exists():
        print(f"[SKIP] Tidak ditemukan: {video_path}")
        return False, False

    send_path = video_path
    compressed = False
    size = file_mb(video_path)

    if size > MAX_TG_MB:
        if allow_compress:
            preview = WORK_DIR / f"preview_{video_path.name}"
            print(f"[INFO] {video_path.name} ({size:.1f} MB) > batas Telegram, membuat pratinjau ringan...")
            if compress_preview(video_path, preview) and file_mb(preview) <= MAX_TG_MB:
                send_path = preview
                compressed = True
            else:
                print(f"[TG WARN] Pratinjau {video_path.name} tetap > {MAX_TG_MB} MB, dilewati.")
                return False, True
        else:
            print(f"[TG WARN] {video_path.name} ({size:.1f} MB) > {MAX_TG_MB} MB, dilewati.")
            return False, True

    data = {
        "chat_id": TG_CHAT_ID,
        "caption": caption[:1000],
        "supports_streaming": "true",
    }
    dur = probe_duration(send_path)
    if dur:
        data["duration"] = str(dur)

    with open(send_path, "rb") as fh:
        ok = tg_call("sendVideo", data=data, files={"video": (send_path.name, fh, "video/mp4")}, timeout=300)
    return ok is not None, compressed


def main():
    if not TG_TOKEN or not TG_CHAT_ID:
        print("[INFO] TG_BOT_TOKEN / TG_CHAT_ID belum diatur. Pengiriman Telegram dilewati.")
        return

    meta = {}
    meta_path = OUT_DIR / "metadata.json"
    if meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))

    naskah = {}
    naskah_path = Path("naskah.json")
    if naskah_path.exists():
        naskah = json.loads(naskah_path.read_text(encoding="utf-8"))

    title = meta.get("title", naskah.get("title", "Episode Baru Mr.X"))
    run_url = f"https://github.com/{GH_REPO}/actions/runs/{GH_RUN_ID}" if GH_RUN_ID else f"https://github.com/{GH_REPO}/actions"

    # 1. Thumbnail
    thumb_path = OUT_DIR / "thumbnail.jpg"
    if thumb_path.exists():
        with open(thumb_path, "rb") as fh:
            tg_call(
                "sendPhoto",
                data={"chat_id": TG_CHAT_ID, "caption": f"Thumbnail — {title}"[:1000]},
                files={"photo": ("thumbnail.jpg", fh, "image/jpeg")},
            )

    # 2. Video utama 16:9
    main_mp4 = OUT_DIR / "utama_16x9.mp4"
    main_dur = probe_duration(main_mp4) if main_mp4.exists() else None
    sent_main, was_compressed = send_video_safe(
        main_mp4,
        f"Video Utama (16:9) — {title}",
        allow_compress=True,
    )

    # 3. 3 Shorts (9:16)
    shorts_meta = {s["id"]: s for s in meta.get("shorts", [])}
    for sid in ("short_1", "short_2", "short_3"):
        sp = OUT_DIR / f"{sid}.mp4"
        if not sp.exists():
            continue
        sm = shorts_meta.get(sid, {})
        cap = f"[{sid.upper()}] {sm.get('angle', '')}\n\n{sm.get('caption', title)}"
        send_video_safe(sp, cap, allow_compress=True)

    # 4. File SEO & prompt gambar
    for doc_name, doc_cap in (
        ("metadata.txt", "Judul, deskripsi, chapter, tag & caption 3 Shorts"),
        ("image_prompts.txt", "Prompt ilustrasi 2D (16:9, warm-soft, tanpa teks)"),
    ):
        dp = OUT_DIR / doc_name
        if dp.exists():
            with open(dp, "rb") as fh:
                tg_call(
                    "sendDocument",
                    data={"chat_id": TG_CHAT_ID, "caption": doc_cap},
                    files={"document": (doc_name, fh, "text/plain")},
                )

    # 5. Pesan kontrol dengan tombol inline
    dur_str = f"{main_dur // 60}m {main_dur % 60:02d}d" if main_dur else "-"
    shots_count = len(naskah.get("shots", []))
    note_lines = []
    if was_compressed and sent_main:
        note_lines.append("ℹ️ Video utama dikirim versi pratinjau ringan; unduh versi HD via tombol Artifact.")
    elif not sent_main:
        note_lines.append("ℹ️ Video utama melebihi batas ukuran Telegram; unduh versi HD via tombol Artifact.")
    extra_note = ("\n" + "\n".join(note_lines)) if note_lines else ""

    summary_html = (
        f"<b>📦 Paket Video Mr.X Siap Dicek</b>\n\n"
        f"<b>Judul:</b> {html.escape(title)}\n"
        f"<b>Durasi utama:</b> {dur_str} ({shots_count} shot)\n"
        f"<b>Run ID:</b> <code>{html.escape(GH_RUN_ID or '-')}</code>"
        f"{extra_note}\n\n"
        f"Pilih tindakan di bawah:"
    )

    approve_cb = f"approve:{GH_RUN_ID}" if GH_RUN_ID else "approve:latest"
    keyboard = {
        "inline_keyboard": [
            [{"text": "✅ Approve (Siap Posting)", "callback_data": approve_cb}],
            [
                {"text": "🔄 Ulang (Uji Pendek)", "callback_data": "rerun:uji_pendek"},
                {"text": "🎬 Render Penuh", "callback_data": "rerun:penuh"},
            ],
            [{"text": "📦 Buka Artifact HD", "url": run_url}],
        ]
    }
    tg_call(
        "sendMessage",
        data={
            "chat_id": TG_CHAT_ID,
            "text": summary_html,
            "parse_mode": "HTML",
            "reply_markup": json.dumps(keyboard),
            "disable_web_page_preview": "true",
        },
    )
    print("[OK] Pengiriman ke Telegram selesai.")


if __name__ == "__main__":
    main()
