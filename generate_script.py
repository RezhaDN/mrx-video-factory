import datetime
import json
import os
import random
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

OUT_DIR = Path("output")
HISTORY_PATH = Path("history.json")
NASKAH_PATH = Path("naskah.json")

WATERMARK = "Mr.X"
VOICE = "id-ID-ArdiNeural"
VOICE_RATE = "-4%"

THEME_BANK = [
    "Pemuda desa diremehkan karena kerja jadi pengepul hasil bumi naik motor tua, 7 tahun kemudian jadi pemilik gudang grosir terbesar di kecamatan.",
    "Karyawan gudang pendiam sering dijadikan bahan candaan rekan kantor karena bekal nasi sederhana, 6 tahun kemudian diam-diam mengakuisisi vendor logistik kantor tersebut.",
    "Montir bengkel kecil dihina keluarga besar saat kumpul Lebaran karena tangan penuh oli, 5 tahun kemudian mengelola 3 cabang bengkel modern dan mempekerjakan keponakannya sendiri.",
    "Penjual kopi gerobak diusir dari depan ruko elite dan ditertawakan penyewa lama, 6 tahun kemudian menjadi pemilik ruko tersebut dan tetap bersikap sopan.",
    "Pria lulusan SMK dianggap tidak punya masa depan oleh mantan calon mertua, 7 tahun kemudian membangun usaha bahan bangunan yang memasok proyek di kotanya.",
    "Sopir pikap sewaan disindir tetangga karena tidak pernah ikut kredit mobil baru, 8 tahun kemudian memiliki armada 6 truk dan rumah tanpa utang.",
    "Pedagang sayur subuh diejek teman sekolah saat reuni karena masih memakai sepatu kerja kusam, 6 tahun kemudian membuka pasar mini yang membantu puluhan petani desa.",
    "Buruh cetak kecil diremehkan manajer baru di tempat kerjanya, 5 tahun kemudian membangun percetakan kemasan sendiri yang memasok merek-merek besar daerah.",
    "Teknisi AC keliling dianggap pekerjaan rendahan oleh tetangga sebelah, 6 tahun kemudian menjadi kontraktor pendingin ruangan untuk gedung dan rumah sakit lokal.",
    "Anak rantau pulang kampung cuma membawa tabungan tipis dan ditertawakan warga warung kopi, 7 tahun kemudian menyulap lahan semak jadi kontrakan dan ruko produktif.",
    "Pembuat mebel kayu sederhana dicibir karena menolak utang konsumtif, 6 tahun kemudian ekspor kecil dan pesanan kafe membuat bengkel kayunya tak pernah sepi.",
    "Tukang las pagar dihina pelanggan sombong yang menawar terlalu sadis, 5 tahun kemudian memimpin bengkel konstruksi baja ringan yang menangani proyek sekolah dan gudang.",
]

VALID_MOTIONS = ("zoom_in", "zoom_out", "pan_left", "pan_right")


def load_history():
    if not HISTORY_PATH.exists():
        return []
    try:
        data = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def pick_theme(custom_theme, history):
    if custom_theme:
        return custom_theme.strip()
    used = {str(item.get("theme", "")).strip().lower() for item in history if isinstance(item, dict)}
    candidates = [t for t in THEME_BANK if t.strip().lower() not in used]
    if not candidates:
        candidates = THEME_BANK
    return random.choice(candidates)


def http_json(url, payload=None, timeout=90):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"}
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def discover_gemini_model(api_key, preferred_model):
    if preferred_model:
        return preferred_model.replace("models/", "").strip()
    url = f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}"
    try:
        res = http_json(url, payload=None, timeout=30)
        models = res.get("models", [])
        skip = ("tts", "image", "embed", "audio", "live", "veo", "imagen", "learnlm", "aqa", "thinking")
        usable = []
        for m in models:
            name = m.get("name", "").replace("models/", "")
            methods = m.get("supportedGenerationMethods", [])
            if "generateContent" not in methods:
                continue
            low = name.lower()
            if "gemini" in low and not any(s in low for s in skip):
                usable.append(name)
        flash = [m for m in usable if "flash" in m.lower() and "lite" not in m.lower()]
        lite = [m for m in usable if "flash" in m.lower()]
        picked = (sorted(flash, reverse=True) or sorted(lite, reverse=True) or sorted(usable, reverse=True))
        if picked:
            print(f"[AI] Model dipilih otomatis: {picked[0]}")
            return picked[0]
    except Exception as exc:
        print(f"[AI WARN] Gagal membaca daftar model: {exc}")
    return None


def extract_json(raw_text):
    text = raw_text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except Exception:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            return json.loads(text[start:end + 1])
        raise


def call_gemini(prompt, api_key, model_name):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.75,
            "responseMimeType": "application/json",
        },
    }
    last_err = None
    for attempt in range(3):
        try:
            res = http_json(url, payload=payload, timeout=120)
            parts = res["candidates"][0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts)
            return extract_json(text)
        except urllib.error.HTTPError as exc:
            last_err = exc
            body = exc.read().decode("utf-8", errors="ignore")[:300]
            print(f"[AI WARN] HTTP {exc.code} (percobaan {attempt + 1}): {body}")
            time.sleep(6 * (attempt + 1))
        except Exception as exc:
            last_err = exc
            print(f"[AI WARN] Error (percobaan {attempt + 1}): {exc}")
            time.sleep(4 * (attempt + 1))
    raise RuntimeError(f"Gemini API gagal: {last_err}")


def generate_with_gemini(theme, mode, api_key, model_name):
    is_full = mode == "penuh"
    outline_prompt = f"""
Kamu penulis naskah cerita narasi Indonesia bergaya illustrated slideshow untuk kanal YouTube Mr.X.
Tema: "{theme}"

Buat JSON murni (tanpa penjelasan lain) dengan struktur:
{{
  "title": "Judul utama klik-tinggi tanpa clickbait murahan, maks 78 karakter",
  "alt_titles": ["Variasi judul 2", "Variasi judul 3"],
  "protagonist": {{"name": "nama pendek", "visual": "deskripsi visual konsisten bahasa Inggris singkat"}},
  "antagonist": {{"name": "nama pendek", "visual": "deskripsi visual konsisten bahasa Inggris singkat"}},
  "thumbnail_text": "2-4 KATA HURUF KAPITAL",
  "thumbnail_sub": "Subjudul pendek 3-6 kata",
  "question_cta": "1 pertanyaan pilihan moral di akhir video untuk memancing komentar",
  "description": "Ringkasan 2 paragraf singkat bahasa Indonesia tanpa emoji berlebihan",
  "hashtags": ["#ceritainspiratif", "#mrx", "#motivasi"],
  "tags": ["kata kunci 1", "kata kunci 2", "kata kunci 3", "kata kunci 4", "kata kunci 5"],
  "acts": [
    {{"act": 1, "name": "Judul Babak 1", "summary": "Ringkasan singkat babak 1 (Hook konflik & teaser)", "shots": {12 if is_full else 4}}},
    {{"act": 2, "name": "Judul Babak 2", "summary": "Ringkasan singkat babak 2 (Titik nol & penolakan)", "shots": {16 if is_full else 4}}},
    {{"act": 3, "name": "Judul Babak 3", "summary": "Ringkasan singkat babak 3 (Disiplin bertumbuh diam-diam)", "shots": {18 if is_full else 0}}},
    {{"act": 4, "name": "Judul Babak 4", "summary": "Ringkasan singkat babak 4 (Lompatan aset & hasil)", "shots": {14 if is_full else 0}}},
    {{"act": 5, "name": "Judul Babak 5", "summary": "Ringkasan singkat babak 5 (Pembalikan elegan & pelajaran)", "shots": {12 if is_full else 0}}}
  ]
}}
"""
    outline = call_gemini(outline_prompt, api_key, model_name)
    acts = [a for a in outline.get("acts", []) if int(a.get("shots", 0)) > 0]
    if not acts:
        raise RuntimeError("Outline babak kosong.")

    all_shots = []
    shot_counter = 1
    for act in acts:
        n_shots = int(act["shots"])
        act_no = int(act["act"])
        print(f"[AI] Menyusun Babak {act_no}: {act['name']} ({n_shots} shot)...")
        act_prompt = f"""
Lanjutkan penulisan naskah cerita Indonesia untuk kanal Mr.X.
Judul: "{outline.get('title')}"
Tema: "{theme}"
Tokoh utama: {json.dumps(outline.get('protagonist'), ensure_ascii=False)}
Pengejek utama: {json.dumps(outline.get('antagonist'), ensure_ascii=False)}
Babak {act_no} dari {len(acts)}: "{act['name']}"
Ringkasan babak ini: "{act['summary']}"

Hasilkan TEPAT {n_shots} shot dalam JSON murni:
{{
  "shots": [
    {{
      "narration": "1 kalimat narasi bahasa Indonesia natural 12-17 kata, sudut pandang orang ketiga, tanpa simbol aneh",
      "duration": 6.5,
      "motion": "zoom_in | zoom_out | pan_left | pan_right",
      "scene_tag": "warung | rumah | pasar | kebun | gudang | kantor | jalan | malam | uang | mobil | sukses",
      "callout": "opsional 2-4 KATA KAPITAL atau null",
      "infographic": null,
      "split": false,
      "image_prompt": "2D digital illustration, clean dark line art, warm-soft palette of cream, warm brown, soft yellow, calm green, [adegan detail sesuai narasi], Indonesian setting, 16:9 aspect ratio, flat soft shading, no text, no watermark, no logo, no letters, no numbers, no speech bubbles, no film grain."
    }}
  ]
}}

Aturan penting:
- Gunakan angka natural dalam teks narasi (misal: tiga juta setengah).
- Hanya 1-2 shot per babak yang boleh memiliki "callout" singkat (maks 26 karakter).
- Di seluruh babak ini, beri maks 1 shot "infographic" jika cocok:
  - Counter: {{"type": "counter", "label": "LABEL KAPITAL", "prefix": "Rp", "start_val": 0, "end_val": 3500000}}
  - Bar chart (harus tepat 2 bar): {{"type": "bar_chart", "title": "JUDUL KAPITAL", "bars": [{{"label": "AWAL", "value": 800000, "display": "Rp800.000", "color": "yellow"}}, {{"label": "AKHIR", "value": 4500000, "display": "Rp4.500.000", "color": "green"}}]}}
- Hindari menaruh "callout" dan "infographic" bersamaan pada shot yang sama.
"""
        act_data = call_gemini(act_prompt, api_key, model_name)
        raw_shots = act_data.get("shots", [])
        if not raw_shots:
            raise RuntimeError(f"Babak {act_no} mengembalikan shot kosong.")
        for idx, rs in enumerate(raw_shots):
            sid = f"S{shot_counter:02d}"
            is_last_in_act = idx == len(raw_shots) - 1
            rs["id"] = sid
            rs["act"] = act_no
            rs["act_name"] = act["name"]
            rs["transition_out"] = "fade_to_black" if is_last_in_act else "crossfade"
            all_shots.append(rs)
            shot_counter += 1
        time.sleep(5)

    outline["shots"] = all_shots
    return outline


def build_fallback_episode(theme, mode):
    shots_full = [
        ("Pagi itu di warung kopi desa, bunyi motor tua Arman selalu memancing tawa yang sama.", "zoom_out", "warung", "6 TAHUN LALU", None, False),
        ("Budi yang baru kredit mobil putih melirik karung di belakang motor Arman lalu menyindir pelan.", "zoom_in", "warung", None, None, False),
        ("Menurut warga warung, sukses tampak dari kilap garasi, bukan debu pasar di jaket lusuh.", "zoom_in", "rumah", "BEDA PENAMPILAN", None, True),
        ("Arman hanya tersenyum tipis, membayar kopi hitamnya, lalu kembali bersiap berangkat sebelum subuh.", "pan_right", "jalan", None, None, False),
        ("Malamnya di meja kayu sempit, Arman membuka buku catatan kusam dan menghitung seluruh sisa modal.", "zoom_in", "uang", None, {"type": "counter", "label": "MODAL AWAL", "prefix": "Rp", "start_val": 0, "end_val": 4000000}, False),
        ("Tanpa utang gengsi, ia mulai menyetor barang segar langsung dari kebun ke warung kecil.", "pan_left", "kebun", None, None, False),
        ("Awal bulan penuh penolakan; tiga lapak pasar menawar terlalu rendah hingga barang hampir layu.", "zoom_in", "pasar", "3 LAPAK MENOLAK", None, False),
        ("Alih-alih menyerah, Arman memperbaiki standar: barang bersih, timbangan jujur, tiba tepat sebelum pagi.", "zoom_out", "gudang", None, None, False),
        ("Satu per satu pemilik warung makan percaya dan mulai memesan pasokan setiap dua hari.", "pan_right", "warung", None, None, False),
        ("Dalam setahun penuh disiplin, laba bersih usahanya melompat jauh melampaui gaji harian lama.", "zoom_in", "uang", None, {"type": "bar_chart", "title": "LABA BERSIH BULANAN", "bars": [{"label": "BULAN 1", "value": 900000, "display": "Rp900.000", "color": "yellow"}, {"label": "BULAN 12", "value": 6500000, "display": "Rp6.500.000", "color": "green"}]}, False),
        ("Tiga tahun berjalan, tabungan dingin itu berubah jadi gudang grosir sederhana di tepi jalan besar.", "zoom_out", "gudang", "TAHUN KE-3", None, False),
        ("Enam tahun kemudian, usaha Budi tersendat dan ia datang mencari pemasok grosir baru.", "pan_left", "kantor", None, None, False),
        ("Wajah Budi terpaku kaku begitu pintu kantor terbuka dan Arman menyambut dengan teh hangat.", "zoom_in", "kantor", "6 TAHUN KEMUDIAN", None, False),
        ("Tak ada balasan sindiran; Arman menawarkan kerja sama profesional dengan syarat yang adil.", "zoom_out", "sukses", None, None, False),
        ("Karena harga diri terbaik bukanlah membalas ejekan, melainkan membuktikan hasil dalam diam.", "zoom_in", "jalan", "SELESAI", None, False),
    ]
    selected = shots_full[:10] if mode != "penuh" else shots_full
    shots = []
    for i, (nar, mot, tag, callout, info, is_split) in enumerate(selected, start=1):
        act = 1 if i <= 4 else (2 if i <= 9 else (3 if i <= 11 else 4))
        act_names = {
            1: "Sindiran di Warung Kopi",
            2: "Ujian dan Standar Baru",
            3: "Lompatan Diam-Diam",
            4: "Pembalikan Elegan",
        }
        is_last = i == len(selected) or (i in (4, 9, 11))
        shots.append({
            "id": f"S{i:02d}",
            "act": act,
            "act_name": act_names[act],
            "narration": nar,
            "duration": 6.8,
            "motion": mot,
            "scene_tag": tag,
            "transition_out": "fade_to_black" if is_last else "crossfade",
            "callout": callout,
            "infographic": info,
            "split": is_split,
            "image_prompt": (
                "2D digital illustration, clean dark line art, warm-soft palette of cream, warm brown, "
                f"soft yellow, calm green, Indonesian {tag} scene depicting: {nar}, "
                "16:9 aspect ratio, flat soft shading, no text, no watermark, no logo, no letters, "
                "no numbers, no speech bubbles, no film grain."
            ),
        })

    return {
        "title": "Dihina Karena Hidup Pas-Pasan, 6 Tahun Kemudian Satu Kampung Datang Padanya",
        "alt_titles": [
            "Ditertawakan Karena Motor Tua, Diam-Diam Jadi Pemilik Gudang Grosir",
            "Beda Nasib 6 Tahun: Antara Cicilan Gengsi dan Membangun Aset Diam-Diam",
        ],
        "thumbnail_text": "DIHINA, LALU KAYA",
        "thumbnail_sub": "6 Tahun Bekerja Dalam Diam",
        "question_cta": "Kalau kamu jadi Arman, tetap membantu Budi secara profesional atau menolak halus? Tulis pendapatmu di komentar.",
        "description": (
            f"Cerita inspiratif bertema: {theme}\n\n"
            "Kisah fiksi tentang kesabaran, menjaga nama baik, dan membangun aset secara diam-diam tanpa terjebak gengsi."
        ),
        "hashtags": ["#ceritainspiratif", "#mrx", "#motivasi", "#kisahnyata", "#finansial"],
        "tags": ["cerita inspiratif", "kisah sukses", "diremehkan", "motivasi hidup", "Mr.X"],
        "shots": shots,
    }


def sanitize_infographic(info):
    if not isinstance(info, dict):
        return None
    itype = info.get("type")
    if itype == "counter":
        try:
            return {
                "type": "counter",
                "label": str(info.get("label", "NILAI"))[:30].upper(),
                "prefix": str(info.get("prefix", "Rp"))[:8],
                "suffix": str(info.get("suffix", ""))[:8],
                "start_val": float(info.get("start_val", 0)),
                "end_val": float(info.get("end_val", 1000000)),
            }
        except Exception:
            return None
    if itype == "bar_chart":
        raw_bars = info.get("bars", [])
        if not isinstance(raw_bars, list) or len(raw_bars) < 2:
            return None
        clean_bars = []
        for idx, b in enumerate(raw_bars[:2]):
            try:
                val = float(b.get("value", 0))
                disp = str(b.get("display", f"Rp{int(round(val)):,}".replace(",", ".")))[:20]
                clean_bars.append({
                    "label": str(b.get("label", f"DATA {idx + 1}"))[:12].upper(),
                    "value": max(0.0, val),
                    "display": disp,
                    "color": "green" if b.get("color") == "green" else "yellow",
                })
            except Exception:
                return None
        return {
            "type": "bar_chart",
            "title": str(info.get("title", "PERBANDINGAN"))[:36].upper(),
            "bars": clean_bars,
        }
    return None


def build_shorts_plan(shots):
    n = len(shots)
    if n < 3:
        return []
    win = min(6, max(3, n // 2))

    s1_start = 0
    s1_end = min(n - 1, win - 1)

    info_indices = [i for i, s in enumerate(shots) if s.get("infographic")]
    if info_indices:
        center = info_indices[0]
        s2_start = max(0, min(n - win, center - win // 2))
        s2_end = min(n - 1, s2_start + win - 1)
    else:
        s2_start = max(0, n // 2 - win // 2)
        s2_end = min(n - 1, s2_start + win - 1)

    s3_end = n - 1
    s3_start = max(0, n - win)

    return [
        {
            "id": "short_1",
            "start_shot": shots[s1_start]["id"],
            "end_shot": shots[s1_end]["id"],
            "hook": "DIREMEHKAN ORANG\nDI DEPAN UMUM",
            "cta": "Tonton cerita penuhnya di kanal Mr.X",
            "angle": "Pemicu emosi pembuka (07.30 WIB)",
        },
        {
            "id": "short_2",
            "start_shot": shots[s2_start]["id"],
            "end_shot": shots[s2_end]["id"],
            "hook": "DISIPLIN KECIL\nHASILNYA BIKIN KAGET",
            "cta": "Kisah lengkap ada di video utama Mr.X",
            "angle": "Bukti angka / titik balik (12.30 WIB)",
        },
        {
            "id": "short_3",
            "start_shot": shots[s3_start]["id"],
            "end_shot": shots[s3_end]["id"],
            "hook": "SAAT YANG MENGEJEK\nDATANG BUTUH BANTUAN",
            "cta": "Simak akhirnya di video utama Mr.X",
            "angle": "Klimaks pembalikan (21.00 WIB)",
        },
    ]


def normalize_episode(ep, theme):
    clean_shots = []
    for i, s in enumerate(ep.get("shots", []), start=1):
        sid = f"S{i:02d}"
        nar = re.sub(r"\s+", " ", str(s.get("narration", "")).strip())
        if not nar:
            continue
        mot = str(s.get("motion", VALID_MOTIONS[i % 4])).strip()
        if mot not in VALID_MOTIONS:
            mot = VALID_MOTIONS[i % 4]
        try:
            dur = float(s.get("duration", 6.5))
        except Exception:
            dur = 6.5
        dur = max(5.0, min(8.5, dur))

        info = sanitize_infographic(s.get("infographic"))
        callout = s.get("callout")
        if callout and info:
            callout = None
        if callout:
            callout = str(callout).strip().upper()[:28]

        is_split = bool(s.get("split"))
        entry = {
            "id": sid,
            "act": int(s.get("act", 1)),
            "act_name": str(s.get("act_name", "Bagian Utama")).strip(),
            "scene_tag": str(s.get("scene_tag", "desa")).strip().lower(),
            "narration": nar,
            "duration": dur,
            "motion": mot,
            "transition_out": "fade_to_black" if s.get("transition_out") == "fade_to_black" else "crossfade",
            "image_prompt": str(s.get("image_prompt", "")).strip(),
        }
        if is_split:
            entry["split"] = {
                "image_left": f"assets/{sid}_left.jpg",
                "image_right": f"assets/{sid}_right.jpg",
                "divider": "solid",
            }
        else:
            entry["image"] = f"assets/{sid}.jpg"

        if callout:
            entry["callout"] = callout
            entry["callout_start"] = 0.6
        if info:
            entry["infographic"] = info
        clean_shots.append(entry)

    if not clean_shots:
        raise RuntimeError("Tidak ada shot valid setelah normalisasi.")
    clean_shots[-1]["transition_out"] = "fade_to_black"

    shorts = build_shorts_plan(clean_shots)
    return {
        "watermark": WATERMARK,
        "voice": VOICE,
        "voice_rate": VOICE_RATE,
        "theme": theme,
        "title": str(ep.get("title", "Cerita Inspiratif Mr.X")).strip(),
        "alt_titles": ep.get("alt_titles", []),
        "thumbnail_text": str(ep.get("thumbnail_text", "DIHINA, LALU BANGKIT")).strip().upper(),
        "thumbnail_sub": str(ep.get("thumbnail_sub", "Bekerja Dalam Diam")).strip(),
        "question_cta": str(ep.get("question_cta", "Menurutmu, apa sikap terbaik saat diremehkan?")).strip(),
        "description": str(ep.get("description", "")).strip(),
        "hashtags": ep.get("hashtags", ["#ceritainspiratif", "#mrx", "#motivasi"]),
        "tags": ep.get("tags", ["cerita inspiratif", "motivasi", "Mr.X"]),
        "shots": clean_shots,
        "shorts": shorts,
    }


def write_prompts_file(naskah):
    lines = [
        f"PROMPT ILUSTRASI 2D - {naskah['title']}",
        "Format wajib: 16:9, line art bersih, palet warm-soft, tanpa teks/watermark baked-in.",
        "=" * 70,
        "",
    ]
    for s in naskah["shots"]:
        lines.append(f"[{s['id']}] (Babak {s['act']} | tag: {s['scene_tag']} | {s['duration']:.1f} dtk)")
        lines.append(f"Narasi: {s['narration']}")
        lines.append(f"Prompt: {s.get('image_prompt', '-')}")
        lines.append("")
    (OUT_DIR / "image_prompts.txt").write_text("\n".join(lines), encoding="utf-8")


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    mode = os.environ.get("MODE", "uji_pendek").strip().lower()
    custom_theme = os.environ.get("CUSTOM_THEME", "").strip()
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    preferred_model = os.environ.get("GEMINI_MODEL", "").strip()

    history = load_history()
    theme = pick_theme(custom_theme, history)
    print(f"[SCRIPT] Mode: {mode} | Tema: {theme}")

    episode = None
    used_ai = False
    if api_key:
        model_name = discover_gemini_model(api_key, preferred_model)
        if model_name:
            try:
                episode = generate_with_gemini(theme, mode, api_key, model_name)
                used_ai = True
                print(f"[AI] Berhasil membuat naskah otomatis dengan {model_name}.")
            except Exception as exc:
                print(f"[AI WARN] Beralih ke template cadangan karena error: {exc}")
    else:
        print("[INFO] GEMINI_API_KEY belum diisi, memakai template cadangan siap uji.")

    if episode is None:
        episode = build_fallback_episode(theme, mode)

    naskah = normalize_episode(episode, theme)
    NASKAH_PATH.write_text(json.dumps(naskah, ensure_ascii=False, indent=2), encoding="utf-8")
    write_prompts_file(naskah)

    if mode == "penuh" and used_ai:
        history.append({
            "date": datetime.date.today().isoformat(),
            "theme": theme,
            "title": naskah["title"],
        })
        HISTORY_PATH.write_text(json.dumps(history[-200:], ensure_ascii=False, indent=2), encoding="utf-8")
        print("[HISTORY] Tema disimpan ke history.json agar tidak duplikat.")

    print(f"[OK] naskah.json selesai ({len(naskah['shots'])} shot, {len(naskah['shorts'])} shorts).")


if __name__ == "__main__":
    main()
