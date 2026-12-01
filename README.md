# Bilingual Books

Công cụ dịch sách tiếng Anh sang tiếng Việt theo từng chương và kho lưu trữ sách song ngữ phục vụ việc học tiếng Anh qua đọc hiểu.

## Phương pháp học

Repo này được thiết kế xoay quanh quy trình đọc **1 chương tiếng Anh → 1 chương tiếng Việt → đối chiếu nhanh**:

1. **Đọc bản tiếng Anh (`en/`)**: Đọc liền mạch cả chương để đoán nghĩa theo ngữ cảnh, đánh dấu lại các câu mơ hồ hoặc từ vựng lặp lại nhiều lần.
2. **Đọc bản tiếng Việt (`vi/`)**: Đọc lại đúng chương đó bằng tiếng Việt để kiểm chứng cách hiểu, nắm bắt sắc thái và chi tiết bị bỏ sót.
3. **Đối chiếu ngược (`bilingual/` hoặc lướt lại `en/`)**: Xem lại những câu đã đánh dấu để gắn nghĩa tiếng Việt vừa hiểu vào đúng cấu trúc tiếng Anh.

## Cấu trúc thư mục đề xuất

```text
billingual-books/
├── README.md
├── AGENTS.md                 # Hướng dẫn cho AI agent khi phát triển code hoặc dịch sách
├── .gitignore
├── .env.example              # Mẫu cấu hình API key & model
├── src/                      # Mã nguồn trình dịch sách
│   ├── parsers/              # Tách chương từ EPUB / PDF / TXT / Markdown
│   ├── translator/           # Pipeline dịch theo chương + glossary + ngữ cảnh
│   ├── exporters/            # Xuất bản đọc (Markdown, HTML, EPUB song ngữ)
│   └── utils/                # Tiện ích dùng chung
├── prompts/                  # Prompt templates & các preset phong cách dịch (styles/)
│   └── styles/               # Preset văn phong theo từng thể loại sách (.md)
├── .artifacts/               # Thư mục lưu file tạm, bản dịch thử nghiệm (được gitignore)
├── books/                    # Kho sách đã và đang dịch
│   └── _template/            # Thư mục mẫu khi thêm một cuốn sách mới
│       ├── meta.json         # Thông tin sách, tiến độ, giọng văn
│       ├── glossary.json     # Từ điển nhân vật, thuật ngữ cố định xuyên suốt sách
│       ├── source/           # File gốc (.epub/.pdf) — mặc định bị gitignore
│       ├── en/               # Các chương tiếng Anh gốc (01-chapter-1.md, ...)
│       ├── vi/               # Các chương đã dịch tiếng Việt (01-chapter-1.md, ...)
│       └── bilingual/        # Bản tổng hợp song ngữ / ghi chú từ vựng hay
└── tests/                    # Kiểm thử cho parser, translator, exporter
```

## Quy ước đặt tên & tổ chức một cuốn sách

Xem hướng dẫn chi tiết từng bước từ file EPUB gốc đến bản dịch hoàn chỉnh tại [WORKFLOW.md](WORKFLOW.md).

Khi thêm sách mới, copy `books/_template/` thành `books/<book-slug>/` (ví dụ `books/atomic-habits/`):

* Tên file chương ở `en/` và `vi/` **phải khớp nhau 1-1** và đánh số thứ tự có số `0` đứng đầu để sắp xếp đúng:
  * `en/01-chapter-1.md` ↔ `vi/01-chapter-1.md`
  * `en/02-chapter-2.md` ↔ `vi/02-chapter-2.md`
* Cập nhật `glossary.json` trước và trong khi dịch để tên nhân vật, địa danh, thuật ngữ chuyên ngành thống nhất từ đầu đến cuối sách.
* Thư mục `books/*/source/` được liệt kê trong `.gitignore` để không đẩy file gốc nặng hoặc có bản quyền lên GitHub.
* Thư mục `.artifacts/` cũng được liệt kê trong `.gitignore` để lưu các file tạm, bản dịch thử nghiệm hoặc so sánh văn phong trước khi chốt đưa vào `books/*/vi/`.

## Lộ trình phát triển trình dịch (`src/`)

- [ ] **Parser**: Tách file `.epub` / `.txt` / `.md` thành từng chương chuẩn hóa trong `en/`.
- [ ] **Glossary Extractor**: Tự động gợi ý danh sách nhân vật & thuật ngữ cần cố định trước khi dịch.
- [ ] **Chapter Translator**: Dịch từng chương giữ nguyên định dạng Markdown, truyền kèm `glossary.json` và tóm tắt chương trước để giữ mạch văn.
- [ ] **Bilingual Exporter**: Tạo file đọc song ngữ hoặc danh sách cụm từ/cấu trúc hay cho từng chương.
- [ ] **Resume & Idempotency**: Bỏ qua các chương đã dịch xong, hỗ trợ dịch tiếp khi bị gián đoạn.
