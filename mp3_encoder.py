# -*- coding: utf-8 -*-
"""
mp3_encoder.py — Chuyển đổi WAV bytes → MP3 bytes bằng lameenc (pure Python).

Yêu cầu:
    pip install lameenc

Nếu chưa cài, mọi lời gọi wav_to_mp3() sẽ ném ImportError.
voice_workers.py đã có try/except để xử lý trường hợp này một cách thân thiện.

Hỗ trợ:
    - WAV 16-bit PCM (mono hoặc stereo)
    - Sample rate bất kỳ (thường 24000 Hz từ VOICEVOX)
    - Bitrate MP3: 128 | 192 | 256 | 320 kbps

Không hỗ trợ:
    - WAV 8-bit, 24-bit, 32-bit float
    - WAV nén (ADPCM, μ-law, ...)
"""
import io
import wave


def wav_to_mp3(wav_bytes: bytes, bitrate: int = 192) -> bytes:
    """
    Chuyển đổi WAV bytes sang MP3 bytes.

    Args:
        wav_bytes: Dữ liệu WAV thô (định dạng PCM 16-bit).
        bitrate: Bitrate MP3 mong muốn (kbps). Giá trị hợp lệ: 32, 40, 48, 56, 64,
                 80, 96, 112, 128, 160, 192, 224, 256, 320.

    Returns:
        bytes của file MP3 hoàn chỉnh (có header ID3v2 nếu cần).

    Raises:
        ImportError: Nếu thư viện lameenc chưa được cài đặt.
        ValueError: Nếu wav_bytes không phải WAV hợp lệ hoặc không phải PCM 16-bit.
    """
    # 1. Kiểm tra thư viện
    try:
        import lameenc
    except ImportError:
        raise ImportError(
            "Chưa cài đặt thư viện lameenc.\n"
            "Vui lòng chạy lệnh: pip install lameenc"
        )

    # 2. Đọc WAV
    try:
        with wave.open(io.BytesIO(wav_bytes), 'rb') as w:
            channels = w.getnchannels()
            sample_width = w.getsampwidth()
            framerate = w.getframerate()
            n_frames = w.getnframes()
            pcm_data = w.readframes(n_frames)
    except wave.Error as e:
        raise ValueError(f"Dữ liệu không phải WAV hợp lệ: {e}")
    except Exception as e:
        raise ValueError(f"Lỗi khi đọc WAV: {e}")

    # 3. Kiểm tra định dạng PCM 16-bit
    if sample_width != 2:
        raise ValueError(
            f"Chỉ hỗ trợ WAV 16-bit PCM. "
            f"File hiện tại là {sample_width * 8}-bit."
        )

    if channels not in (1, 2):
        raise ValueError(
            f"Chỉ hỗ trợ mono (1 kênh) hoặc stereo (2 kênh). "
            f"File hiện tại có {channels} kênh."
        )

    # 4. Cấu hình encoder
    encoder = lameenc.Encoder()
    encoder.set_bit_rate(bitrate)
    encoder.set_in_sample_rate(framerate)
    encoder.set_channels(channels)
    encoder.set_quality(2)  # 0 = chậm nhất/chất lượng cao nhất, 9 = nhanh nhất

    # lameenc yêu cầu bitrate >= 32 kbps
    if bitrate < 32:
        encoder.set_bit_rate(32)

    # 5. Encode
    try:
        mp3_data = encoder.encode(pcm_data)
        mp3_data += encoder.flush()
    except Exception as e:
        raise ValueError(f"Lỗi khi encode MP3: {e}")

    return mp3_data


def convert_file(wav_path: str, mp3_path: str, bitrate: int = 192) -> None:
    """
    Tiện ích: đọc file WAV, chuyển sang MP3, ghi ra file.

    Args:
        wav_path: Đường dẫn file WAV nguồn.
        mp3_path: Đường dẫn file MP3 đích.
        bitrate: Bitrate MP3 (kbps).
    """
    with open(wav_path, 'rb') as f:
        wav_bytes = f.read()

    mp3_bytes = wav_to_mp3(wav_bytes, bitrate)

    with open(mp3_path, 'wb') as f:
        f.write(mp3_bytes)


# ==========================================
# Test nhanh khi chạy trực tiếp
# ==========================================
if __name__ == '__main__':
    import sys

    if len(sys.argv) < 3:
        print("Cách dùng: python mp3_encoder.py <input.wav> <output.mp3> [bitrate]")
        print("Ví dụ:     python mp3_encoder.py test.wav test.mp3 192")
        sys.exit(1)

    wav_file = sys.argv[1]
    mp3_file = sys.argv[2]
    br = int(sys.argv[3]) if len(sys.argv) > 3 else 192

    try:
        convert_file(wav_file, mp3_file, br)
        print(f"✅ Đã chuyển đổi thành công: {mp3_file} ({br} kbps)")
    except Exception as e:
        print(f"❌ Lỗi: {e}", file=sys.stderr)
        sys.exit(1)