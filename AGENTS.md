# AGENTS.md

Hướng dẫn dành cho AI agent làm việc trong repository `billingual-books`.

## 1. Mục tiêu của Repository

Repository này phục vụ 2 mục đích song song:
1. **Xây dựng trình dịch sách (`src/`, `prompts/`, `tests/`)**: Tách sách tiếng Anh theo chương, dịch sang tiếng Việt tự nhiên, nhất quán thuật ngữ và xuất bản đọc phục vụ học tiếng Anh.
2. **Lưu trữ thư viện sách song ngữ (`books/`)**: Lưu bản tiếng Anh theo chương, bản dịch tiếng Việt tương ứng, glossary và ghi chú học tập.

## 2. Cấu trúc thư mục

- `src/parsers/`: Đọc và chuẩn hóa file đầu vào (`.epub`, `.pdf`, `.txt`, `.md`) thành các file chương trong `books/<slug>/en/`.
- `src/translator/`: Logic dịch từng chương sử dụng `meta.json` và `glossary.json` của sách.
- `src/exporters/`: Xuất bản đọc song ngữ (Markdown, HTML, hoặc EPUB).
- `prompts/`: Lưu các prompt template tách biệt khỏi code logic.
- `books/_template/`: Mẫu chuẩn cho mỗi cuốn sách mới. Không sửa thành sách cụ thể.
- `books/<book-slug>/`:
  - `meta.json`: Thông tin sách, thể loại, giọng văn, tiến độ dịch.
  - `glossary.json`: Bảng ánh xạ tên nhân vật, địa danh, thuật ngữ, quy tắc văn phong.
  - `en/`: Các chương tiếng Anh gốc (`01-chapter-1.md`, ...).
  - `vi/`: Các chương tiếng Việt tương ứng (`01-chapter-1.md`, ...).
  - `bilingual/`: Bản song ngữ hoặc ghi chú từ vựng/cấu trúc theo chương.
  - `source/`: File gốc (`.epub`, `.pdf`, ...), được `.gitignore` bỏ qua.

## 3. Quy tắc khi làm việc với code (`src/`, `prompts/`, `tests/`)

- **An toàn bí mật & bản quyền**:
  - Không bao giờ commit API key, `.env`, hoặc file sách gốc trong `books/*/source/`.
  - Nếu cần biến môi trường mới, cập nhật `.env.example` với giá trị rỗng.
- **Tính bền vững & có thể chạy lại (Idempotent / Resumable)**:
  - Pipeline dịch phải chạy theo từng chương độc lập, lưu kết quả ngay sau mỗi chương xong.
  - Không tự ý ghi đè file trong `vi/` đã tồn tại trừ khi người dùng yêu cầu rõ ràng (hoặc có cờ `--force`).
- **Tách biệt prompt và code**:
  - Lưu prompt template trong `prompts/` thay vì hardcode chuỗi prompt dài trong mã nguồn.
- **Kiểm thử**:
  - Mọi parser, logic tách chương, ghép glossary và exporter mới đều nên có unit test tương ứng trong `tests/` (dùng fixture nhỏ, không dùng file sách thật).

## 4. Quy tắc khi dịch sách (`books/`)

- **Đồng bộ tên file**: Mỗi file trong `vi/` phải trùng tên và thứ tự với file trong `en/` (ví dụ `01-the-beginning.md`).
- **Tuân thủ `glossary.json`**: Trước khi dịch chương mới, luôn đọc `meta.json` và `glossary.json` của cuốn sách đó. Nếu gặp nhân vật/thuật ngữ mới quan trọng, cập nhật vào `glossary.json` để các chương sau dùng thống nhất.
- **Chất lượng bản dịch**:
  - Dịch tự nhiên, đúng văn phong thể loại (`fiction` giàu hình ảnh, `non-fiction` rõ ràng mạch lạc), tránh dịch từng từ cứng nhắc.
  - Giữ nguyên cấu trúc đoạn văn, tiêu đề, trích dẫn và định dạng Markdown so với bản `en/` để người học dễ đối chiếu khi đọc lại.
  - Không tự ý tóm tắt hay cắt bớt nội dung của chương gốc.
