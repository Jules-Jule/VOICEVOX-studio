# UPGRADE_GUIDE — từ bản `_1` lên v2

## 1. Cài đặt
1. Sao lưu thư mục app hiện tại. Chép **toàn bộ** thư mục `voice_app_v2/` đè vào (hoặc dùng làm thư mục mới).
2. `pip install -r requirements.txt` (bắt buộc: `PySide6`, `requests`; tuỳ chọn: `lameenc`, `deep-translator`, `pykakasi`).
3. Đặt engine tại `<thư mục app>\VOICEVOX_ENGINE\windows-nvidia\run.exe` (hoặc chọn đường dẫn ở **Công cụ → Cài đặt**). App cũng tự thử `windows-directml`, `windows-cpu`, biến môi trường `VOICEVOX_ENGINE_PATH`.
4. Chạy `python voice_main_app.py`.
5. (Tuỳ chọn) `sh run_tests.sh` — 57 test, không cần Qt/VOICEVOX.

| File | Việc cần làm |
|---|---|
| `voice_main_app.py`, `voice_workers.py` | **Viết lại** (thay hẳn) |
| `voice_api.py`, `voice_combo_widget.py` | **Vá nhỏ** (bỏ `filter_speakers` hỏng; sửa gradient ô bảng) — thay hẳn |
| `voice_model.py`, `voice_script_io.py`, `voice_script_modes.py`, `voice_presets.py`, `voice_ymm4.py`, `voice_engine.py`, `voice_text.py`, `voice_runtime.py`, `voice_dialogs.py` | **Mới** |
| `voice_analyzer.py`, `voice_knowledge.py`, `voice_cache.py`, `auto_save.py`, `mp3_encoder.py` | **Không đổi** (bản sao từ bản `_1` của bạn) |
| `presets.json` cũ | Dùng tiếp được — tự nâng cấp khi engine tải xong |
| `.autosave/` cũ | Phục hồi được nội dung; VA/Style của session cũ không khôi phục (định dạng cũ chỉ lưu chuỗi hiển thị) |

## 2. Tính năng mới — cách dùng
- **Tự chạy engine:** `main()` bật `run.exe` *trước khi* dựng cửa sổ; cửa sổ chờ engine sẵn sàng (đèn 🟢/🟡/🔴). Engine đã chạy sẵn ⇒ dùng lại và **không tắt** khi thoát; chỉ tắt engine do app bật.
- **Phiên mới (Ctrl+N)** / kéo-thả file vào cửa sổ / hỏi lưu khi thoát.
- **Chế độ gán VA** (combo trên cùng): *Tự nhận diện* (thấy ≥ 2 dòng `口コミx（yy歳・nghề・男性/女性）` ⇒ Ichikumi, ngược lại Multi) · *Multi* · *Mono* · *Ichikumi* · *Tắt*. **Gán lại: F5** (Undo được).
- **Narrator:** lưu giọng bằng **"Lưu preset"** với tên chứa `narrator` hoặc `MC` (hoặc dùng nút **"Đặt giọng đang chọn làm Narrator…"** — tự đặt tên `Narrator - <VA>`). Preset narrator xuất hiện trong ô *Narrator*.
  - Tắt tự động gán ⇒ mọi dòng dùng Narrator.
  - Bật tự động gán mà không tìm được VA ⇒ dòng **để trống (tô vàng)**.
  - **Narrator → Đổi VA narrator…** ⇒ mọi dòng narrator đổi sang preset mới (1 bước Undo).
- **Ichikumi:** header, intro, outro do Narrator đọc; mỗi testimonial 1 VA theo giới/tuổi (không trùng VA Narrator; xoay vòng). Cột **Vai** hiện `🎙 Tiêu đề` / `👤 #n`; chọn dòng ⇒ tooltip cột Nội dung cho biết lý do gán. `男女`/`夫婦`/thiếu giới tính ⇒ mặc định để trống + cảnh báo (đổi ở Cài đặt). Tiêu đề thiếu nghề (`口コミ3（71歳・女性）`) vẫn nhận diện được; dòng `口コミ<số>…` không đọc được sẽ được liệt kê trong cảnh báo.
- **Thông số theo dòng:** chọn dòng ⇒ slider hiện giá trị của dòng đó; chọn dòng chưa sửa ⇒ về mặc định; cột ⚙️ (🎨 nếu do preset) đánh dấu dòng đã chỉnh; **double-click slider = về mặc định**; chọn nhiều dòng ⇒ áp cho tất cả.
- **Trễ / lặng:** *Trễ sau dòng này* (riêng dòng) · *Trễ giữa câu mặc định* · *Lặng đầu/cuối file*. Nghe thử và xuất dùng đúng cùng giá trị.
- **Nghe thử:** phát dần theo câu; **bấm lại hoặc `Esc` = ngắt ngay**; cache âm thanh nên nghe lại/xuất lại dòng không đổi gần như tức thì.
- **Xuất YMM4:** *File → Xuất kịch bản YMM4…* (không cần tạo audio): chọn CSV/TXT/TSV, tách mỗi câu một dòng, chú thích `# 口コミx`, và **bảng ánh xạ (VA, style) → tên nhân vật YMM4** (lưu ở `ymm4_characters.json`). Kèm file `_nhanvat.txt` liệt kê nhân vật phải tạo trong *File → Character Edit*. Trong YMM4: *Tools → 台本編集/台本読み込み → chọn file → タイムラインに追加*.
- **Phím tắt:** Ctrl+Z / Ctrl+Y (Ctrl+Shift+Z) · Ctrl+N/O/S · Ctrl+Shift+Y (YMM4) · F5 gán lại · F2 sửa · Ins/Shift+Ins chèn · Del xoá · Ctrl+↑/↓ di chuyển · Ctrl+G gán VA · Ctrl+P preset · Esc dừng nghe.

## 3. Checklist thử trên máy bạn (≈ 10 phút)
1. Mở app khi engine **chưa chạy** → đèn 🟡 rồi 🟢; danh sách VA hiện và có màu.
2. Mở kịch bản Ichikumi mẫu → thông báo chọn Narrator → chọn → intro/header/outro cùng 1 giọng; mỗi testimonial 1 giọng; `口コミ24` tô vàng.
3. Chọn dòng 1 → chỉnh âm lượng 1.50 → chọn dòng 2 (về 1.00) → chọn lại dòng 1 (hiện 1.50); thấy ⚙️.
4. Chèn/di chuyển/xoá vài dòng rồi **Ctrl+Z** nhiều lần → trở về nguyên trạng; **Ctrl+Y** → làm lại.
5. Chọn 1 đoạn dài → Nghe thử → nghe đoạn đầu nhanh; bấm Nghe thử dòng khác **giữa chừng** → âm cũ tắt ngay.
6. Đặt *Trễ giữa câu* = 3 s, nghe thử 2 dòng liền → thấy khoảng lặng 3 s.
7. *Narrator → Đổi VA narrator…* → mọi dòng 🎙 đổi giọng; Ctrl+Z hoàn tác.
8. Xuất MP3 (cần `lameenc`) và WAV; mở file kiểm tra độ dài/khoảng lặng; thử **Huỷ khi đang Tạm dừng**.
9. Xuất YMM4 (CSV) → mở bằng YMM4 theo bước ở mục 2; nếu báo sai tên nhân vật ở dòng đầu, thử **UTF-8 không BOM**.
10. Đóng app khi có thay đổi → hộp *Lưu/Bỏ/Huỷ*; mở lại → chỉ hỏi phục hồi nếu bạn chọn Lưu.

**Chẩn đoán nhanh (làm TRƯỚC khi báo lỗi):** mở app → menu **Trợ giúp → Chẩn đoán phiên bản & dữ liệu…** → gửi nội dung (hoặc `logs/diagnostic.txt`). Tiêu đề cửa sổ phải hiện **v2.0.2**; thanh trạng thái sau khi mở kịch bản Ichikumi phải có "đọc được 25/25 dòng 口コミ".

**Nếu app treo / "Not responding":** đợi ~10 s rồi mở `logs/hang.log` (tự ghi stack mọi luồng) và gửi kèm `logs/app.log`.

Gặp lỗi: gửi `logs/app.log` (xoay vòng, tối đa 4 file × 1 MB).
