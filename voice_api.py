# -*- coding: utf-8 -*-
"""
voice_api.py — Giao tiếp HTTP với VOICEVOX Engine (local).
"""
import urllib.parse
import requests


class VoiceVoxError(Exception):
    pass


class VoiceVoxConnectionError(VoiceVoxError):
    pass


def _is_local_url(url):
    try:
        return (urllib.parse.urlparse(url).hostname or "") in ("127.0.0.1", "localhost", "::1")
    except Exception:
        return False


class VoiceVoxAPI:
    def __init__(self, base_url="http://127.0.0.1:50021"):
        self.base_url = base_url.rstrip("/")
        self._session = requests.Session()
        if _is_local_url(self.base_url):
            self._session.trust_env = False

    def close(self):
        try:
            self._session.close()
        except Exception:
            pass

    def _get(self, path, timeout=10, **kw):
        try:
            r = self._session.get(f"{self.base_url}{path}", timeout=timeout, **kw)
            r.raise_for_status()
            return r
        except requests.exceptions.RequestException as e:
            raise VoiceVoxConnectionError(f"Không kết nối được VOICEVOX Engine ({self.base_url}): {e}") from e

    def is_alive(self, timeout=2.0):
        try:
            return self._session.get(f"{self.base_url}/version", timeout=timeout).status_code == 200
        except requests.exceptions.RequestException:
            return False

    def get_version(self):
        try:
            return self._get("/version", timeout=5).json()
        except Exception:
            return "unknown"

    def get_speakers(self):
        try:
            return self._get("/speakers", timeout=15).json()
        except VoiceVoxConnectionError:
            raise
        except Exception as e:
            raise VoiceVoxError(f"Lỗi đọc danh sách speakers: {e}") from e

    def synthesize(self, text, va_id, style_id, speed=1.0, pitch=0.0, intonation=1.0, volume=1.0,
                   pre_silence=None, post_silence=None):
        """Tổng hợp 1 đoạn văn thành bytes WAV. (`va_id` giữ lại để tương thích chữ ký cũ)."""
        try:
            q = self._session.post(f"{self.base_url}/audio_query",
                                   params={"text": text, "speaker": style_id}, timeout=30)
            q.raise_for_status()
            aq = q.json()
        except requests.exceptions.ConnectionError as e:
            raise VoiceVoxConnectionError(f"Mất kết nối VOICEVOX khi tạo audio_query: {e}") from e
        except requests.exceptions.Timeout as e:
            raise VoiceVoxConnectionError(f"VOICEVOX phản hồi quá lâu (audio_query): {e}") from e
        except requests.exceptions.RequestException as e:
            raise VoiceVoxError(f"Lỗi audio_query (style_id={style_id}): {e}") from e

        aq["speedScale"] = speed
        aq["pitchScale"] = pitch
        aq["intonationScale"] = intonation
        aq["volumeScale"] = volume
        if pre_silence is not None:
            aq["prePhonemeLength"] = float(pre_silence)
        if post_silence is not None:
            aq["postPhonemeLength"] = float(post_silence)

        try:
            s = self._session.post(f"{self.base_url}/synthesis",
                                   params={"speaker": style_id}, json=aq, timeout=90)
            s.raise_for_status()
            return s.content
        except requests.exceptions.ConnectionError as e:
            raise VoiceVoxConnectionError(f"Mất kết nối VOICEVOX khi synthesis: {e}") from e
        except requests.exceptions.Timeout as e:
            raise VoiceVoxConnectionError(f"VOICEVOX phản hồi quá lâu (synthesis): {e}") from e
        except requests.exceptions.RequestException as e:
            raise VoiceVoxError(f"Lỗi synthesis (style_id={style_id}): {e}") from e