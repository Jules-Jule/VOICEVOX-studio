# PROJECT_SPEC.md — VoiceVOX Studio Editor Pro (v2)

> **Cho mọi AI đọc vào:** đây là nguồn sự thật của dự án. Đọc hết **mục 5** trước khi viết code.
> Nhãn **[CHƯA XÁC MINH]** = chưa chạy trên Qt/VOICEVOX/YMM4 thật; hãy kiểm tra trước khi coi là đúng.

## 1. Mục đích & định hướng
Biến kịch bản tiếng Nhật (`.txt`/`.srt`) thành audio đa giọng (WAV/MP3) **hoặc** kịch bản chuẩn **YMM4** (CSV/TXT/TSV, không cần audio) bằng VOICEVOX Engine chạy local. Mỗi dòng có 1 VA + style, tự gán theo ngữ cảnh rồi người dùng chỉnh như editor. Người dùng: người Việt làm video/audio drama/truyện (đặc biệt kịch bản **Ichikumi** — "口コミ" người cao tuổi). Giao diện 100% tiếng Việt.

**QoL bắt buộc:** tự chạy engine · Undo/Redo mọi thao tác · thông số theo dòng · nghe thử phát dần & ngắt ngay · Phiên mới · auto-save có ý nghĩa · menu VA tô màu (nam xanh / nữ đỏ-hồng, tuổi càng cao càng đậm).

## 2. Kiến trúc & công nghệ
**PySide6** + `requests`; VOICEVOX Engine `http://127.0.0.1:50021`; `wave` (stdlib) ghép WAV; `lameenc` (tuỳ chọn) MP3. **Cấm** PyQt5/6, pydub, ffmpeg, audioop. Python 3.x / Windows.

```
voice_main_app.py     UI (VoiceTTSApp) — chỉ là VIEW của ScriptModel; main() bật engine trước khi dựng cửa sổ
voice_model.py        LineData (bất biến, uid) + ScriptModel + UndoManager (snapshot, gộp thao tác)   [thuần Python]
voice_script_io.py    đọc .txt/.srt → list[LineData] (giữ blank_before)                               [thuần Python]
voice_script_modes.py chế độ gán auto/mono/multi/ichikumi/off + Narrator + VoicePicker               [thuần Python]
voice_presets.py      PresetStore (presets.json, lưu tên JP, tag narrator)                             [thuần Python]
voice_ymm4.py         xuất YMM4 TXT/CSV/TSV + ánh xạ nhân vật                                          [thuần Python]
voice_engine.py       tìm run.exe, EngineLauncher (start/wait_ready/stop)                              [thuần Python]
voice_text.py         tách câu/đoạn (TTS, phụ đề)                                                      [thuần Python]
voice_runtime.py      app_dir(), Settings(settings.json), log xoay vòng, excepthook, watchdog     voice_diag.py  kiểm tra đồng bộ phiên bản + báo cáo chẩn đoán
voice_workers.py      ExportThread, PreviewThread(phát dần), SpeakerLoaderThread, EngineStartThread, AudioCache, AudioPlayer
voice_dialogs.py      Ymm4Dialog, SettingsDialog
voice_analyzer.py     ContextAnalyzer (chế độ multi/mono)         voice_knowledge.py  PROFILE 39 VA (giới/tuổi cấp VA+style)
voice_cache.py        VACache (cache JSON dịch tên) + NameResolver  voice_combo_widget.py  màu, delegate, VAPickerDialog
voice_api.py          VoiceVoxAPI + exceptions                     auto_save.py / mp3_encoder.py
tests/                57 test (lõi + worker + luồng app bằng stub Qt)     VA_desc.txt  ghi chú tay — nguồn gốc của PROFILE
```
**Luồng:** `file → load_script → assign(mode) → ScriptModel → table (view) → chỉnh (qua model) → _build_rows (DÙNG CHUNG) → PreviewThread | ExportThread | export_ymm4`.

## 3. Kiểm kê tính năng (đã code)
| Tính năng | Nơi | Kiểm chứng |
|---|---|---|
| Mở `.txt/.srt`, kéo-thả, Phiên mới | main, script_io | test lõi ✅ |
| Chế độ gán: tự nhận diện / multi / mono / **Ichikumi** / tắt; gán lại F5 | script_modes | test trên kịch bản 003 ✅ |
| **Ichikumi:** header+intro+outro = Narrator; mỗi testimonial 1 VA theo (giới, tuổi), loại trừ VA narrator, xoay vòng; `男女` → trống | script_modes | ✅ |
| **Narrator** (preset tên chứa narrator/MC), **Đổi VA narrator** (1 bước Undo) | presets, model, main | ✅ |
| Undo/Redo mọi thao tác, gộp kéo slider | model, main | ✅ |
| Thông số theo dòng (speed/pitch/intonation/volume/delay), ⚙️/🎨, double-click reset, nhiều dòng | model, main | ✅ (UI qua stub) |
| Nghe thử phát dần + ngắt ngay (session) + cache LRU | workers | ✅ (player qua stub) |
| Xuất WAV/MP3/cả hai, streaming `.part`, retry, Pause/Resume/Cancel, trễ+lặng đầu/cuối | workers | ✅ WAV · MP3 **[CHƯA XÁC MINH]** |
| **Xuất YMM4** CSV/TXT/TSV (escape `\「\」`, chú thích `#`, tách câu, ánh xạ nhân vật, checklist) | ymm4, dialogs | ✅ định dạng · nhập YMM4 thật **[CHƯA XÁC MINH]** |
| **Tự chạy engine** (+ fallback không GPU, dùng lại engine có sẵn, chỉ tắt engine của mình) | engine, workers | ✅ tiến trình giả · `run.exe`/`--use_gpu` thật **[CHƯA XÁC MINH]** |
| Bộ lọc giới/tuổi/style, menu màu, cache JSON tên VA/style | cache, combo | (giữ từ `_1`) |
| Auto-save (lưu tên JP; thoát sạch → xoá), phục hồi, preset, log, excepthook | main, runtime | ✅ |

## 4. Pain points còn lại
1. `analyze_script` (multi/mono) chạy trên luồng UI → đơ với kịch bản rất lớn.
2. Nhóm **nữ già** chỉ 3 VA → lặp giọng khi nhiều testimonial nữ già.
3. YMM4 không mang thông số riêng từng dòng.
4. Chất lượng multi/mono phụ thuộc `voice_analyzer.py` (chưa có bộ test dữ liệu riêng).
5. Toàn bộ giao diện thật, MP3, YMM4 thật, engine thật: **[CHƯA XÁC MINH]** (xem `UPGRADE_GUIDE.md` §3).
6. Chưa có: từ điển phát âm, xuất theo từng 口コミ, credit VOICEVOX tự sinh, đóng gói PyInstaller (xem `AUDIT_REPORT.md` §5).

## 5. Quy chuẩn cho các lần update
**A. Môi trường:** chỉ PySide6; không pydub/ffmpeg/audioop; không hardcode đường dẫn người dùng; thư viện tuỳ chọn phải import an toàn; VOICEVOX chỉ cần `style_id`; style không `talk` bị bỏ.
**B. Dữ liệu:** mọi thay đổi dữ liệu đi qua `ScriptModel` (Undo/Redo); **cấm** lưu trạng thái theo chỉ số dòng — dùng `uid`; `LineData` bất biến (không sửa `settings` tại chỗ). VA/Style lưu bằng **tên JP** (không chuỗi hiển thị/`style_id`); `style_id` chỉ resolve lúc chạy. Không fallback âm thầm sang giọng đầu tiên.
**C. Nghiệp vụ gán VA:** không tìm được VA ⇒ **để trống + tô vàng** (chỉ chế độ *Tắt* mới dùng Narrator cho mọi dòng). Narrator = preset tên chứa `narrator`/`MC`/`ナレーター`. Ichikumi: Narrator đọc intro/header/outro; 1 testimonial = 1 VA; không dùng VA của Narrator cho testimonial. Tiêu đề `口コミx（…）` đọc **khoan dung** (nghề tuỳ chọn; giới tính 男性/女性/男女/夫婦; tuổi 歳/代); dòng nghi là tiêu đề mà không đọc được phải được **cảnh báo**, không bỏ sót im lặng.
**D. Luồng & phát âm:** tín hiệu của thread nền chỉ nối vào **phương thức của QWidget/QObject** (CẤM lambda/hàm trần — chúng chạy ở luồng nền và đụng widget sai luồng); **trên Windows phát âm thanh bằng `winsound` trong thread riêng (KHÔNG dùng Qt Multimedia — dễ treo UI)**; `stop()` luôn tăng mã phiên; mọi module có `MODULE_VERSION` và app từ chối chạy nếu lệch; luôn có watchdog `hang.log` + menu Chẩn đoán.
**D2. Nghe thử/xuất:** dùng **một** hàm dựng tham số (`_build_rows`); nghe thử mới ⇒ `start_session()` ngắt ngay + bỏ kết quả muộn; giữ tham chiếu thread tới khi xong; không `terminate()`; ghi file nguyên tử (`.part`/`.tmp` + `os.replace`); thiếu `lameenc` ⇒ vẫn giữ WAV; nhập số bằng spinbox có khoảng hợp lệ.
**E. Lỗi:** không `except` nuốt lỗi; lỗi hiện ở `status_label`/hộp thoại và ghi `logs/app.log`.
**F. Giao diện:** chuỗi tiếng Việt; màu theo `voice_combo_widget`; menu/phím tắt đồng bộ; lambda nối vào `QAction.triggered`/`addAction` phải nhận `*_` (tránh `checked` đè tham số mặc định).
**G. Cách AI trả lời:** nêu file+hàm đổi; đưa khối **hoàn chỉnh**; mọi thay đổi **kèm test chạy thật** (`sh run_tests.sh`, thêm test cho lõi mới); **báo trung thực phần đã chạy và phần chưa** (đặc biệt Qt thật, VOICEVOX thật, YMM4 thật); không giao code chưa biên dịch.
