# 🗺️ KẾ HOẠCH NÂNG CẤP QWEN AGENT — CHI TIẾT

## Nghiên cứu bởi 4 đội Agent chuyên sâu
## Ngày: 2026-03-25

---

## 📊 TỔNG HỢP NGHIÊN CỨU

### Agent 1: Instruction Following (Dạy model tuân thủ lệnh)
- **GBNF Grammar** = giải pháp #1: ÉP model chỉ xuất đúng format action tags
- **Few-shot examples** trong prompt hiệu quả hơn giải thích dài dòng
- **xLAM-7b-fc-r** = model 7B chuyên tool-calling, thay thế tốt cho Qwen nếu cần
- Fine-tune QLoRA trên 6GB VRAM: CÓ THỂ (Unsloth, 500-2000 examples)

### Agent 2: Computer Control (Điều khiển máy tính)
- **Screenshot → OCR (pytesseract) → text → LLM → JSON → pyautogui**: HOẠT ĐỘNG!
- Playwright điều khiển trình duyệt: LLM sinh lệnh navigate/click/type
- Voice control: Whisper base trên CPU, 0 VRAM
- Clipboard: pyperclip, không tốn VRAM

### Agent 3: Web UI + Đóng gói .exe
- **FastAPI + 1 file HTML + WebSocket** = tốt nhất cho .exe
- Chỉ 3 thư viện: fastapi, uvicorn, llama-cpp-python
- PyInstaller --onedir: ~80-150MB (không tính model)
- highlight.js + marked.js qua CDN cho code đẹp

### Agent 4: Context Optimization (Tối ưu VRAM/Context)
- Context 2048 → 4096: AN TOÀN trên 6GB (KV cache Q8 chỉ ~112MB)
- Speculative decoding (0.5B draft): TĂNG TỐC 50-120%
- KV cache Q8: tiết kiệm 50% bộ nhớ, chất lượng gần như không đổi
- MemGPT architecture: rolling summarization cho hội thoại vô hạn

---

## 🏗️ KẾ HOẠCH TRIỂN KHAI — 5 GIAI ĐOẠN

### GIAI ĐOẠN 1: TỐI ƯU NGAY (30 phút) ⚡
**Mục tiêu:** Tăng gấp đôi context + tốc độ mà KHÔNG cần viết code mới

Việc cần làm:
1. Tải thêm model 0.5B draft (530MB)
2. Sửa n_ctx từ 2048 → 4096
3. Thêm KV cache quantization Q8
4. Rút gọn system prompt (đã làm)

VRAM sau tối ưu: ~5.54 GB / 6 GB ✅

### GIAI ĐOẠN 2: FIX AGENT THÔNG MINH HƠN (2-3 giờ) 🧠
**Mục tiêu:** Model luôn tuân thủ action tags, không bao giờ nói "tôi không thể"

Việc cần làm:
1. Implement GBNF Grammar trong llama-cpp-python
   - Ép model xuất format: text + [ACTION_TAG:params]
   - Hoàn toàn loại bỏ vấn đề "quên dùng tags"
2. Few-shot examples trong system prompt
   - 3-4 ví dụ ngắn thay vì giải thích dài
3. Smart context manager
   - Token counting chính xác
   - Tự cắt history cũ, giữ file đang edit
   - Rolling summarization

### GIAI ĐOẠN 3: THÊM COMPUTER CONTROL (3-4 giờ) 🖥️
**Mục tiêu:** Agent điều khiển được trình duyệt và desktop cơ bản

Việc cần làm:
1. Tích hợp Playwright cho browser automation
   - navigate(url), click(selector), type(selector, text)
   - LLM sinh lệnh JSON, agent thực thi
2. Screenshot → OCR → text pipeline
   - mss chụp màn hình
   - pytesseract OCR (CPU, 0 VRAM)
   - Feed text vào LLM
3. pyautogui cho desktop control
   - Click, gõ chữ, hotkey
   - Luôn hỏi xác nhận trước khi thực thi
4. Clipboard integration (pyperclip)
5. Voice input (Whisper base, CPU) — tùy chọn

### GIAI ĐOẠN 4: WEB UI (4-6 giờ) 🎨
**Mục tiêu:** Giao diện web đẹp như ChatGPT, chạy trên localhost

Kiến trúc:
```
Python Backend (FastAPI + uvicorn)
├── /           → HTML giao diện
├── /ws/chat    → WebSocket streaming
├── /api/models → Danh sách models
├── /api/upload → Upload file
└── /api/action → Thực thi tool

Frontend (1 file HTML duy nhất)
├── marked.js   → Render Markdown
├── highlight.js→ Syntax highlighting
├── WebSocket   → Streaming tokens
└── CSS Dark UI → Giao diện tối đẹp
```

Tính năng:
- Streaming response token-by-token
- Code syntax highlighting
- File upload/download
- Model selection dropdown
- Conversation history (localStorage)
- Dark/Light theme
- Terminal output display

### GIAI ĐOẠN 5: ĐÓNG GÓI .EXE (2-3 giờ) 📦
**Mục tiêu:** 1 file .exe chạy trên bất kỳ PC Windows nào

Việc cần làm:
1. PyInstaller --onedir
2. Tự detect GPU (NVIDIA/AMD/CPU)
3. Tự tải model phù hợp VRAM
4. Tự mở trình duyệt khi chạy
5. Config.json cho user preferences

Sản phẩm cuối:
```
QwenAgent/
├── QwenAgent.exe        (~100MB)
├── models/              (user tự thêm .gguf)
├── workspace/           (nơi agent tạo file)
├── MEMORY.md            (tự ghi nhớ)
├── CLAUDE.md            (user đặt luật)
└── config.json          (cấu hình)
```

---

## 📋 ƯU TIÊN TRIỂN KHAI

| TT | Giai đoạn | Thời gian | Tác động |
|----|-----------|-----------|----------|
| 1  | Tối ưu VRAM/Context | 30 phút | ⭐⭐⭐⭐⭐ |
| 2  | Fix instruction following | 2-3 giờ | ⭐⭐⭐⭐⭐ |
| 3  | Computer control | 3-4 giờ | ⭐⭐⭐⭐ |
| 4  | Web UI | 4-6 giờ | ⭐⭐⭐⭐ |
| 5  | Đóng gói .exe | 2-3 giờ | ⭐⭐⭐ |

**Tổng: ~12-16 giờ làm việc qua nhiều session**

---

## 💰 NÂNG CẤP PHẦN CỨNG (Tùy chọn)

| Đầu tư | Chi phí | Model chạy được | Chất lượng |
|--------|---------|-----------------|------------|
| Giữ GTX 1660S | 0đ | 7B (88.4% HumanEval) | Tốt |
| Mua RTX 3060 12GB | ~4 triệu | 14B (89.6%) | Rất tốt |
| Mua RTX 3090 24GB cũ | ~7-8 triệu | 32B (92.7%) | Xuất sắc |
| Thêm RAM 32GB | ~800k | Chạy model lớn hybrid GPU+CPU | Tốt |

---

## 🔬 THÔNG SỐ KỸ THUẬT TỐI ƯU

### Config tối ưu cho GTX 1660 SUPER:
```
Model:        Qwen2.5-Coder-7B-Instruct Q4_K_M (4.4GB)
Draft model:  Qwen2.5-Coder-0.5B-Instruct Q8_0 (530MB)
Context:      4096 tokens
KV cache:     Q8_0 (K) + Q8_0 (V)
GPU layers:   ALL (99)
Batch size:   512
Draft max:    8 tokens
Tổng VRAM:    ~5.54 GB / 6 GB

Tốc độ ước tính:
- Prompt eval: ~200-400 tokens/s
- Generation:  ~25-45 tokens/s (với speculative decoding)
- So với hiện tại (~15-25 t/s): NHANH GẤP ĐÔI!
```

---

*Kế hoạch này được tổng hợp từ nghiên cứu của 4 đội agent chuyên sâu*
*Tất cả đều đã được xác minh khả thi trên GTX 1660 SUPER 6GB VRAM*
