# -*- coding: utf-8 -*-
r"""
voice_kakiniwa.py — Xuất YMM4受け渡しパック (timeline.json v1) tương thích plugin KakiniwaYmm4Import.

Tuân thủ docs/pack-format.md:
  * JSON UTF-8 KHÔNG BOM, indent=2, ensure_ascii=False, camelCase, thời gian tính bằng giây.
  * Hỗ trợ gán tự động ảnh nền (bg), BGM (bgm/bgm_stop), SE ở mỗi dòng tiêu đề 口コミ, ghi chú stage.
  * Tùy chọn copy asset vào <pack_dir>/assets/{backgrounds,bgm,se}/ (đường dẫn tương đối an toàn)
    hoặc trỏ đường dẫn cục bộ hợp lệ (từ chối UNC \\server\...).
  * Hỗ trợ ngắt dòng ≤ 40 ký tự:
      - pack40 / sentence: tách từng event `serif` (giữ pause=0 ở các mảnh giữa)
      - two_line: giữ 1 event, xuống dòng \n trong `text` và đặt bản liền vào `reading`
"""
import json
import os
import shutil
from dataclasses import dataclass, field

from voice_model import DEFAULTS, effective
from voice_runtime import APP_NAME, APP_VERSION
from voice_text import split_for_subtitle, wrap_japanese_lines
from voice_ymm4 import YMM4_CHAR_MAP, map_key, resolve_ymm4_base_name

FORMAT_VERSION = 1
_IMG_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".avif", ".svg"}
_AUD_EXT = {".wav", ".mp3", ".ogg", ".flac", ".m4a", ".aac", ".opus"}


@dataclass
class KakiniwaOptions:
    title: str = "Kịch bản"
    episode: str = "Tập 1"
    voice_layer_mode: str = "perCharacter"      # "perCharacter" | "single"
    chars_per_second: float = 6.0
    serif_gap: float = 0.2
    stage_seconds: float = 2.0
    split_mode: str = "pack40"                  # "none" | "sentence" | "pack40" | "two_line"
    max_chars: int = 40
    include_stage_headers: bool = False
    bg_path: str = ""
    bgm_path: str = ""
    header_se_path: str = ""
    copy_assets: bool = True
    narrator_name: str = ""
    name_map: dict = field(default_factory=dict)
    char_map: dict = field(default_factory=dict)


def _validate_local_asset(path, allowed_exts):
    p = (path or "").strip()
    if not p:
        return None
    if p.startswith("\\\\") or p.startswith("//"):
        raise ValueError(f"Từ chối đường dẫn mạng UNC (bảo mật pack-format): {p}")
    ext = os.path.splitext(p)[1].lower()
    if ext not in allowed_exts:
        raise ValueError(f"Đuôi file không hợp lệ ({ext}): {p}")
    if not os.path.isfile(p):
        raise FileNotFoundError(f"Không tìm thấy file tài nguyên: {p}")
    return os.path.abspath(p)


def _prepare_asset(src_path, kind_dir, allowed_exts, pack_dir, copy_assets):
    abs_src = _validate_local_asset(src_path, allowed_exts)
    if not abs_src:
        return None
    fname = os.path.basename(abs_src)
    name = os.path.splitext(fname)[0]
    if copy_assets and pack_dir:
        rel_dir = os.path.join("assets", kind_dir)
        abs_dir = os.path.join(pack_dir, rel_dir)
        os.makedirs(abs_dir, exist_ok=True)
        abs_dst = os.path.join(abs_dir, fname)
        if os.path.abspath(abs_src) != os.path.abspath(abs_dst):
            shutil.copy2(abs_src, abs_dst)
        return {"name": name, "path": f"assets/{kind_dir}/{fname}"}
    return {"name": name, "path": abs_src}


def _scene_label(ln):
    if ln.section == "intro":
        return "Mở đầu"
    if ln.section == "outro":
        return "Kết"
    if ln.section in ("header", "body") and ln.group:
        return f"口コミ{ln.group}"
    return ""


def _split_line_for_kakiniwa(text, opts):
    """Trả về list[(display_text, reading_or_none)]."""
    if opts.split_mode == "none":
        return [(text, None)]
    if opts.split_mode == "two_line":
        lim = opts.max_chars if opts.max_chars > 0 else 40
        wrapped = wrap_japanese_lines(text, lim)
        if len(wrapped) > 1:
            return [("\n".join(wrapped), text)]
        return [(text, None)]
    parts = split_for_subtitle(text, opts.max_chars, "pack40" if opts.split_mode == "pack40" else "sentence")
    return [(p, None) for p in parts] if parts else [(text, None)]


def build_pack(lines, opts, pack_dir=None):
    """
    Dựng dict `timeline.json` v1 + báo cáo {events, characters, missing}.
    Nếu `pack_dir` != None và `opts.copy_assets=True` thì copy asset vào `pack_dir/assets/...`.
    """
    opts = opts or KakiniwaOptions()
    cmap = opts.char_map if opts.char_map else YMM4_CHAR_MAP

    bg_asset = _prepare_asset(opts.bg_path, "backgrounds", _IMG_EXT, pack_dir, opts.copy_assets)
    bgm_asset = _prepare_asset(opts.bgm_path, "bgm", _AUD_EXT, pack_dir, opts.copy_assets)
    se_asset = _prepare_asset(opts.header_se_path, "se", _AUD_EXT, pack_dir, opts.copy_assets)

    # 1. Gom characters[] theo cặp (va, style) thực sự xuất hiện
    chars, char_id_by_key, missing = [], {}, []
    for ln in lines:
        if not ln.text.strip() or not ln.has_voice():
            continue
        is_narr = bool(opts.narrator_name and ln.narrator)
        key = ("__narr__", opts.narrator_name) if is_narr else (ln.va, ln.style)
        if key in char_id_by_key:
            continue
        cid = f"c{len(chars) + 1}"
        char_id_by_key[key] = cid
        if is_narr:
            ymm4_name = opts.narrator_name
            disp_name = opts.narrator_name
        else:
            mk = map_key(ln.va, ln.style)
            ymm4_name = opts.name_map.get(mk) or opts.name_map.get(ln.va) or resolve_ymm4_base_name(ln.va, cmap)
            disp_name = ymm4_name
        chars.append({
            "id": cid,
            "name": disp_name,
            "ymm4Name": ymm4_name,
            "portraitDir": None,
            "expressions": [],
            "voice": {
                "engine": "voicevox",
                "preset": ln.style,
                "params": {
                    "speed": float(effective(ln, "speed", DEFAULTS["speed"])),
                    "pitch": float(effective(ln, "pitch", DEFAULTS["pitch"])),
                    "intonation": float(effective(ln, "intonation", DEFAULTS["intonation"])),
                    "volume": float(effective(ln, "volume", DEFAULTS["volume"])),
                },
            },
        })

    # 2. Dựng events[]
    events = []
    t = 0.0
    no = 0
    cps = max(1.0, float(opts.chars_per_second))
    gap = max(0.0, float(opts.serif_gap))
    first_scene = next((_scene_label(ln) for ln in lines if ln.text.strip()), "")

    if bg_asset:
        no += 1
        events.append({"no": no, "scene": first_scene, "type": "bg", "start": 0.0, "seconds": 0.0, "asset": bg_asset})
    if bgm_asset:
        no += 1
        events.append({"no": no, "scene": first_scene, "type": "bgm", "start": 0.0, "seconds": 0.0, "asset": bgm_asset})

    for i, ln in enumerate(lines):
        raw_text = ln.text.strip()
        if not raw_text:
            continue
        if not ln.has_voice():
            missing.append(i)
            continue

        scene = _scene_label(ln)
        is_narr = bool(opts.narrator_name and ln.narrator)
        key = ("__narr__", opts.narrator_name) if is_narr else (ln.va, ln.style)
        cid = char_id_by_key[key]
        ymm4_name = next(c["ymm4Name"] for c in chars if c["id"] == cid)

        if opts.include_stage_headers and ln.section == "header":
            no += 1
            events.append({
                "no": no, "scene": scene, "type": "stage",
                "start": round(t, 3), "seconds": round(float(opts.stage_seconds), 3),
                "text": raw_text,
            })

        line_delay = float(ln.settings.get("delay", gap))
        chunks = _split_line_for_kakiniwa(raw_text, opts)
        for k, (disp_txt, reading_txt) in enumerate(chunks):
            no += 1
            spoken = reading_txt or disp_txt
            dur = round(max(0.4, len(spoken) / cps), 3)
            pause = round(max(0.0, line_delay - gap), 3) if k == len(chunks) - 1 else 0.0
            se_list = [se_asset] if (k == 0 and ln.section == "header" and se_asset) else []
            events.append({
                "no": no,
                "scene": scene,
                "type": "serif",
                "start": round(t, 3),
                "seconds": dur,
                "pause": pause,
                "speaker": cid,
                "speakerName": ymm4_name,
                "expression": None,
                "text": disp_txt,
                "reading": reading_txt,
                "se": se_list,
            })
            t += dur + gap + pause

    if bgm_asset:
        no += 1
        events.append({"no": no, "scene": first_scene, "type": "bgm_stop", "start": round(t, 3), "seconds": 0.0})

    pack = {
        "version": FORMAT_VERSION,
        "generator": {"name": APP_NAME, "version": APP_VERSION},
        "title": opts.title or "Kịch bản",
        "episode": opts.episode or "Tập 1",
        "timing": {
            "charsPerSecond": round(cps, 3),
            "serifGap": round(gap, 3),
            "stageSeconds": round(float(opts.stage_seconds), 3),
        },
        "layers": {
            "voice": opts.voice_layer_mode if opts.voice_layer_mode in ("perCharacter", "single") else "perCharacter",
        },
        "characters": chars,
        "events": events,
    }
    report = {"events": len(events), "serifs": sum(1 for e in events if e["type"] == "serif"),
              "characters": chars, "missing": missing}
    return pack, report


def export_kakiniwa_pack(lines, pack_dir, opts):
    """Ghi <pack_dir>/timeline.json (UTF-8 KHÔNG BOM) + copy asset nếu chọn."""
    os.makedirs(pack_dir, exist_ok=True)
    pack, report = build_pack(lines, opts, pack_dir=pack_dir)
    out_json = os.path.join(pack_dir, "timeline.json")
    tmp = out_json + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(pack, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, out_json)
    report["path"] = out_json
    report["pack_dir"] = pack_dir
    return report


MODULE_VERSION = "2.0.2"