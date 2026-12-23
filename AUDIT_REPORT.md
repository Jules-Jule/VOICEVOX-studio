# AUDIT_REPORT — Rà soát code & pipeline (bản `_1` của bạn → v2)

Phạm vi: `voice_main_app_1.py`, `voice_workers_1.py`, `voice_analyzer_1.py`, `voice_api_1.py`, `voice_cache_1.py`, `voice_combo_widget_1.py`, `voice_knowledge_1.py`, `auto_save_1.py`, `mp3_encoder_1.py` + kịch bản mẫu Ichikumi (003) + tài liệu YMM4.

**Cách kiểm chứng:** 57 test tự động (`sh run_tests.sh`) — phần lõi chạy thật (model, Undo/Redo, Ichikumi trên file 003, YMM4, preset, khởi chạy engine giả bằng tiến trình thật, ghép WAV, huỷ khi pause…), còn **giao diện chạy bằng stub Qt** (bắt lỗi tên/logic, *không* kiểm tra hiển thị). Mục **⚠ Chưa xác minh** ở cuối là những thứ chỉ máy bạn mới thử được.

---

## 1. Lỗi / mâu thuẫn tìm thấy và trạng thái

| # | Mức | Phát hiện (trong bản `_1`) | Xử lý trong v2 |
|---|---|---|---|
| A1 | 🔴 | **Dòng tiêu đề `口コミx（…）` bị gán cho VA thường** (analyzer áp header cho chính dòng header); `load_txt` **bỏ dòng trống** nên mất cấu trúc intro/testimonial/outro | Chế độ **Ichikumi** riêng; loader giữ `blank_before`; header/intro/outro → Narrator; mỗi testimonial đúng 1 VA |
| A2 | 🔴 | Thông số theo dòng lưu theo **chỉ số dòng** (`_line_settings[row]`) → lệch khi chèn/xoá/di chuyển; `swap_rows` mất màu/ROLE | `ScriptModel` + `LineData` bất biến, thông số đi theo `uid` |
| A3 | 🔴 | **Undo/Redo chỉ phủ chèn/xoá/di chuyển**; không phủ đổi VA, thông số, preset, gán tự động, sửa text; undo dùng chỉ số cũ | Undo/Redo snapshot cho **mọi** thao tác; kéo slider gộp thành 1 bước; hiện tên bước ở menu |
| A4 | 🔴 | **Nghe thử không ngắt được**: thread cũ không `cancel()`, player không `stop()`; kết quả cũ trả muộn vẫn phát; ghi đè `self.pthread` khi thread còn chạy | `start_session()` dừng ngay + mã phiên bỏ kết quả muộn; giữ tham chiếu thread tới khi xong; phím **Esc** |
| A5 | 🟠 | Đoạn dài chờ tổng hợp cả đoạn mới phát | **Phát dần** theo câu (đoạn đầu ngắn) + cache âm thanh LRU |
| A6 | 🟠 | **Silence/Trễ "không có tác dụng"**: **nghe thử dùng `gap=0.1` cố định** (bỏ qua ô Trễ); ô "Silence" thực chất được dùng làm `pre/post_silence` của *từng* dòng/đoạn (không phải lặng đầu/cuối file như nhãn gợi ý) trong khi `lead/tail_silence` của xuất luôn = 0; `float(le_silence.text() or 0.0)` ném `ValueError` khi gõ sai; engine tự thêm 0.1 s mỗi câu nên giá trị nhỏ khó nhận ra | Dùng `QDoubleSpinBox`; **lặng đầu/cuối FILE** + **trễ giữa câu (có thể riêng từng dòng)** áp **giống nhau** ở nghe thử & xuất; pre/post của engine hạ còn 0.05 s |
| A7 | 🟠 | Nghe thử ≠ xuất: preview dùng giá trị slider hiện tại cho dòng không tuỳ chỉnh, export dùng mặc định | Một hàm duy nhất `_build_rows()` cho cả hai |
| A8 | 🟠 | `ParameterWidget` là **mã chết**, dùng `QDoubleSpinBox` **chưa import** và scale sai (`value * singleStep`) | Xoá |
| A9 | 🟠 | Auto-save **hỏi phục hồi mỗi lần mở** dù đã thoát sạch; lưu **chuỗi hiển thị** VA/Style (vỡ khi cache dịch đổi); chỉ lưu màu nền | Lưu tên JP; thoát sạch ⇒ xoá auto-save; thoát khi chưa lưu ⇒ hỏi *Lưu / Bỏ / Huỷ*; tương thích định dạng cũ (`c1`) |
| A10 | 🟠 | Preset lưu **chuỗi hiển thị** → hỏng khi dịch đổi | Preset lưu tên JP + tự nâng cấp preset cũ; ghi nguyên tử; file hỏng → `.corrupt` |
| A11 | 🟠 | Lỗi trong slot Qt **không được ghi log/không báo** → cảm giác "bấm không phản ứng" | `setup_logging()` (logs/app.log xoay vòng) + `install_excepthook()` hiện hộp thoại |
| A12 | 🟠 | Chọn MP3 mà thiếu `lameenc` ⇒ **từ chối xuất hoàn toàn** (người dùng mất cả lượt tổng hợp) | Vẫn xuất & **giữ WAV** + báo rõ; ghi `.mp3.tmp` rồi đổi tên |
| A13 | 🟡 | `closeEvent` dùng `terminate()` cho thread | `cancel()` + `wait(3000)`; chỉ tắt engine do app bật |
| A14 | 🟡 | `voice_api_1.filter_speakers` lại đọc `speaker_gender` (engine **không có** trường này) | Xoá hàm (bộ lọc thật ở `NameResolver`) |
| A15 | 🟡 | `voice_combo_widget_1.tint_item` dựng gradient bằng `item.sizeHint()` (không hợp lệ cho ô bảng → gradient suy biến) | `ObjectBoundingMode` toạ độ 0..1 |
| A16 | 🟡 | Hộp "tên file xuất" lấy từ nhãn ("Chưa chọn file (.wav") | Lấy từ đường dẫn thật hoặc `output_audio` |
| A17 | 🟡 | Dòng chèn mới không có VA → export lỗi "không hợp lệ" | Dòng chèn thừa hưởng VA/thông số của dòng kề |
| A18 | 🟡 | Xuất khi còn dòng chưa gán: báo lỗi chung, không chỉ ra dòng | Đề nghị dùng Narrator cho dòng trống, hoặc **chọn sẵn** các dòng đó |
| A19 | 🔴 | **(Lỗi của tôi ở v2) Ichikumi bỏ sót tiêu đề "so le"**: regex bắt buộc đủ 3 mục `歳・nghề・giới tính` ⇒ `口コミ3（71歳・女性）` (thiếu nghề) và `口コミ13（79歳・…・夫婦）` không khớp ⇒ bị coi là thân testimonial trước, đọc bằng VA thường (thấy trên ảnh chụp: chỉ 17/25 tiêu đề được nhận) | Parser mới tách mục theo `・`: tuổi (`65歳`/`七十歳`/`70代`), giới tính (`男性 女性 男女 夫婦`…), **nghề tuỳ chọn**; cảnh báo mọi dòng `口コミ<số>` mà không đọc được; tuỳ chọn *Cài đặt → giới tính không rõ* (để trống / nam / nữ) |
| A20 | 🔴 | **(Lỗi của tôi ở v2) Treo sau khi nghe thử.** Tìm thấy 3 rủi ro thật trong code v2: (1) `th.status.connect(lambda …)` / `th.finished.connect(lambda …)` — lambda KHÔNG có "người nhận" nên PySide chạy nó ở **luồng worker** ⇒ gọi `QLabel.setText` từ luồng sai; (2) phát bằng `QBuffer` + `setSourceDevice` rồi đóng/xoá buffer lúc backend còn đọc; (3) đổi nguồn phát **ngay trong** callback `mediaStatusChanged` | Mọi tín hiệu của worker nối vào **phương thức của QWidget** (chạy ở luồng giao diện); phát bằng **file WAV tạm** + `setSource`; chuyển đoạn kế bằng `QTimer.singleShot(0)` kèm mã phiên; lỗi phát ⇒ nhảy đoạn kế; dọn file tạm khi thoát; test lint cấm lambda trên tín hiệu worker. **Chưa xác nhận trên Qt thật** ⇒ thêm **watchdog**: UI đứng > 8 s tự ghi stack mọi luồng vào `logs/hang.log` |
| A21 | 🔴 | **Treo sau nghe thử vẫn còn ở 2.0.1** (người dùng báo). Chưa có `hang.log` nên chưa biết chính xác điểm kẹt; nghi phạm lớn nhất còn lại là **Qt Multimedia (QMediaPlayer, backend FFmpeg/WASAPI)** trên Windows: kẹt khi phát xong/đổi nguồn | **Bỏ hẳn Qt Multimedia trên Windows**: phát bằng `winsound` trong **thread riêng** (giao diện không còn chạm vào âm thanh); ngắt bằng `PlaySound(None, SND_PURGE)`; `stop()` luôn tăng mã phiên nên đoạn đến muộn sau Esc cũng bị bỏ (bản Qt cũ chưa bỏ được). Qt Multimedia chỉ còn dùng ở hệ điều hành khác. Thêm log từng đoạn ("phát đoạn …") để xem điểm cuối cùng nếu vẫn treo |
| A22 | 🔴 | **"Đã cập nhật mà lỗi y nguyên"**: thư mục chạy lẫn file cũ/mới (đã xảy ra: ảnh chụp lần 2 vẫn là 17/25 đúng như bản 2.0.0) | Mọi module có `MODULE_VERSION`; **app từ chối khởi động** và liệt kê file lệch; `check_install.py` cũng kiểm; tiêu đề cửa sổ hiện `v2.0.2`; menu **Trợ giúp → Chẩn đoán** ghi `logs/diagnostic.txt` (đường dẫn từng module, số tiêu đề nhận/dòng `口コミ`); thanh trạng thái hiện "đọc được X/Y dòng 口コミ"; phục hồi session của bản khác ⇒ cảnh báo bấm F5 gán lại |

## 2. Quy tắc nghiệp vụ đã chuẩn hoá (để các AI/lần sau không mâu thuẫn)
1. **Không tìm được VA ⇒ để trống + tô vàng** (không đoán bừa). Chỉ khi *Tắt tự động gán* thì mọi dòng dùng Narrator (hoặc giọng đang chọn).
2. **Narrator = preset có tên chứa `narrator` / `MC` / `ナレーター`.** Dòng narrator được đánh dấu `narrator=True` ⇒ "Đổi VA narrator" đổi **tất cả** trong 1 bước Undo.
3. **Ichikumi:** intro + `口コミ…` + outro ⇒ Narrator; mỗi testimonial ⇒ 1 VA theo (giới tính, tuổi) của tiêu đề, **loại trừ VA của Narrator**, xoay vòng để testimonial liền kề khác giọng; giọng robot/rối (`quirk`) chỉ dùng khi hết lựa chọn.
4. **`男女` / `夫婦` / thiếu giới tính ⇒ mặc định để trống + cảnh báo** (kịch bản 003 có `口コミ24（67歳・民生委員・男女）`); đổi ở Cài đặt (nam/nữ).
5. **Outro** = các đoạn (cách bởi dòng trống) sau thân testimonial **cuối cùng**. Đổi bằng `IchikumiConfig.trailing_paragraphs_are_outro` nếu kịch bản khác quy ước.
6. Tuổi → nhóm: ≤12 trẻ con · ≤29 trẻ · <60 trưởng thành · ≥60 già (`AnalyzerConfig`).

## 3. Còn tồn tại / giới hạn đã biết
- `analyze_script` (chế độ multi/mono) chạy trên luồng UI → kịch bản hàng nghìn dòng có thể đơ vài giây (đã đổi con trỏ chờ). Nên chuyển sang QThread.
- Chất lượng gán ở chế độ **multi/mono** vẫn là của `voice_analyzer.py` của bạn (không đổi).
- Nhóm **nữ già** chỉ có 3 VA (中部つるぎ, 猫使アル/おちつき, 波音リツ) ⇒ kịch bản có nhiều testimonial nữ già sẽ **lặp giọng** (đã xoay vòng, không tránh được hoàn toàn). Có thể nới `ages` trong `va_overrides.json`.
- YMM4 chỉ có "tên nhân vật + lời thoại" ⇒ **không mang** thông số riêng từng dòng.
- Nghe thử/xuất chia câu ⇒ ngữ điệu **giữa các câu** có thể khác chút so với đọc cả đoạn.

## 4. ⚠ Chưa xác minh (cần thử trên máy bạn)
1. **Giao diện thật bằng PySide6** (môi trường kiểm thử không có PySide6): bố cục, màu, menu, phím tắt, kéo-thả. Hãy chạy checklist trong `UPGRADE_GUIDE.md`.
2. **VOICEVOX Engine thật**: đường dẫn `VOICEVOX_ENGINE\windows-nvidia\run.exe`, cờ **`--use_gpu`** (tôi mặc định thêm cho bản nvidia và tự chạy lại không GPU nếu tiến trình chết sớm; chỉnh ở Cài đặt nếu engine của bạn khác), `taskkill` khi thoát.
3. **Nhập vào YMM4 thật**: định dạng theo đúng mục 15 của tài liệu (TXT `名前「…」` có escape `\「 \」`; CSV không tiêu đề). BOM UTF-8 là tuỳ chọn (mặc định **có** BOM, khớp "CSV UTF-8" của Excel) — nếu YMM4 báo sai tên ở dòng đầu, đổi sang "UTF-8 không BOM".
4. **Hết treo sau nghe thử** (A20): đã loại 3 rủi ro nhưng chưa tái hiện được trên Qt thật. Nếu còn treo: gửi `logs/hang.log`.
5. **MP3**: sandbox không có `lameenc`; đã test nhánh "thiếu lib → giữ WAV", chưa test nhánh encode thật.

## 5. Đề xuất để đạt chuẩn production / publish
**P0 — trước khi phát hành**
- Smoke test thủ công trên Windows sạch (checklist), build bằng **PyInstaller** (`--windowed`; đã tính `sys.frozen` ở `app_dir()`), kèm `requirements.txt`.
- **Điều khoản VOICEVOX / từng nhân vật:** thường yêu cầu ghi credit dạng `VOICEVOX:<tên nhân vật>` khi dùng giọng. Nên **tự sinh file credit** theo các VA thực sự có trong kịch bản (kiểm tra điều khoản từng VA trước khi công bố).
- Trình hướng dẫn lần đầu: chọn `run.exe`, kiểm tra GPU/CPU, tạo Narrator mặc định.
- Quản lý phiên bản `settings.json` (đã có khoá mặc định; thêm `schema` khi đổi cấu trúc).

**P1 — giá trị lớn cho người làm nội dung**
- **Từ điển phát âm** (API `user_dict` của VOICEVOX) + sửa accent: lỗi đọc chữ Hán là vấn đề chất lượng số 1.
- **Xuất theo từng 口コミ** (1 file/testimonial) + **SRT/mốc chương theo độ dài audio thực** (YMM4 tự dựng timeline, nhưng quy trình chỉ-audio cần mốc).
- Cache âm thanh **ghi ra đĩa** (xuất lại chỉ tổng hợp dòng đã đổi) + ETA khi xuất.
- Chuyển `analyze_script` sang QThread kèm thanh tiến trình; tuỳ chọn 2 luồng tổng hợp song song.
- Tự gom "dòng cần kiểm tra" (cờ `warn`) thành danh sách nhảy tới.

**P2 — chất lượng kỹ thuật**
- CI chạy test (`QT_QPA_PLATFORM=offscreen` để chạy cả giao diện Qt thật); thêm test dữ liệu cho `voice_analyzer`.
- i18n (hiện chuỗi nằm trong code), phím tắt tuỳ chỉnh, chế độ tối.
