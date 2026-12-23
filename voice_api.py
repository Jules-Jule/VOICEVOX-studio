# -*- coding: utf-8 -*-
"""
voice_api.py — VOICEVOX API wrapper (đã bỏ filter_speakers hỏng: engine không có trường speaker_gender;
dùng NameResolver.filter_speakers trong voice_cache.py).
"""
import requests

class VoiceVoxError(Exception):
    pass

class VoiceVoxConnectionError(VoiceVoxError):
    pass

class VoiceVoxAPI:
    def __init__(self, host="http://127.0.0.1:50021"):
        self.host = host.rstrip("/")
        self.speakers = []
        self._s = requests.Session()

    def is_alive(self, timeout=2.0):
        try:
            return self._s.get(f"{self.host}/version", timeout=timeout).ok
        except requests.RequestException:
            return False

    def get_version(self):
        try:
            return str(self._s.get(f"{self.host}/version", timeout=3).json())
        except Exception:
            return ""

    def _req(self, method, path, timeout, **kw):
        try:
            r = self._s.request(method, f"{self.host}{path}", timeout=timeout, **kw)
            r.raise_for_status()
            return r
        except (requests.ConnectionError, requests.Timeout) as e:
            raise VoiceVoxConnectionError(f"Mất kết nối VOICEVOX ({path}): {e}") from e
        except requests.HTTPError as e:
            body = e.response.text[:200] if e.response is not None else ""
            raise VoiceVoxError(f"VOICEVOX trả lỗi {path}: {e} {body}") from e

    def get_speakers(self, talk_only=True):
        data = self._req("GET", "/speakers", 8).json()
        if talk_only:
            clean = []
            for sp in data:
                sts = [st for st in sp.get("styles", []) if st.get("type", "talk") == "talk"]
                if sts:
                    sp = dict(sp, styles=sts)
                    clean.append(sp)
            data = clean
        self.speakers = data
        return data

    def get_styles_for_speaker(self, speaker):
        return speaker.get("styles", [])

    def synthesize(self, text, va_id, style_id, speed=1.0, pitch=0.0, intonation=1.0,
                   volume=1.0, pre_silence=None, post_silence=None):
        if not text or not text.strip():
            raise ValueError("Văn bản rỗng")
        q = self._req("POST", "/audio_query", 15, params={"text": text, "speaker": style_id}).json()
        q["speedScale"] = float(speed)
        q["pitchScale"] = float(pitch)
        q["intonationScale"] = float(intonation)
        q["volumeScale"] = float(volume)
        if pre_silence is not None:
            q["prePhonemeLength"] = max(0.0, float(pre_silence))
        if post_silence is not None:
            q["postPhonemeLength"] = max(0.0, float(post_silence))
        return self._req("POST", "/synthesis", 90, params={"speaker": style_id}, json=q).content