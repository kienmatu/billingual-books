# Quy trình Thêm & Dịch Sách Mới (`WORKFLOW.md`)

Tài liệu này mô tả quy trình chuẩn từ lúc nhận một file sách gốc (`.epub`, `.txt`, `.md`) cho đến khi tách chương, định dạng đẹp bản tiếng Anh, dịch sang tiếng Việt và xuất bản đọc song ngữ.

---

## Tổng quan 5 bước

```text
[1. Chuẩn bị thư mục & lưu bản gốc]
        │
        ▼
[2. Tách EPUB & Format bản tiếng Anh (en/)]
        │
        ▼
[3. Khởi tạo meta.json & glossary.json]
        │
        ▼
[4. Dịch từng chương sang tiếng Việt (vi/)]
        │
        ▼
[5. Kiểm tra & Xuất bản đọc song ngữ (bilingual/)]
```

---

## Bước 1: Chuẩn bị thư mục sách & Lưu bản gốc

1. Copy thư mục mẫu `books/_template/` thành `books/<book-slug>/` (viết thường, nối bằng dấu gạch ngang, ví dụ `books/watership-down/`).
2. Copy file sách gốc vào `books/<book-slug>/source/`.
   * Thư mục `source/` đã được cấu hình trong `.gitignore` nên sẽ được lưu cục bộ để đối chiếu mà không đẩy file nặng/bản quyền lên GitHub.

---

## Bước 2: Tách EPUB & Format bản tiếng Anh (`en/`)

File EPUB (đặc biệt các file convert từ PDF hoặc Calibre) thường gặp các vấn đề:
* Nhiều chương bị gộp chung vào một vài file HTML lớn (`index_split_000.html`, ...).
* Dư khoảng trắng kép giữa các từ, lỗi dính chữ hoặc ngắt dòng vụn.
* Các đoạn **đề từ (epigraph)**, **thơ**, **lời trích dẫn**, **tiêu đề phần (PART)** và **tiêu đề chương** chỉ là thẻ `<p>` bình thường thay vì heading hoặc blockquote.

### Quy chuẩn định dạng cho mỗi file trong `en/`

* **Đặt tên file**: Đánh số có số `0` đứng đầu để giữ đúng thứ tự:
  * `00-front-matter.md` (Lời cảm ơn / Lời tựa, nếu có)
  * `01-the-notice-board.md`, `02-the-chief-rabbit.md`, ...
  * `51-epilogue.md`, `52-lapine-glossary.md` (Phần kết / Phụ lục, nếu có)
* **Tiêu đề (Headings)**:
  * Nếu chương mở đầu một Phần mới: dùng `# PART I: The Journey` ở trên, rồi `## 1. The Notice Board`.
  * Nếu là chương bình thường: dùng `# 1. The Notice Board` (hoặc `# Chapter 1: ...`).
* **Đề từ (Epigraphs) & Thơ**:
  * Đưa vào blockquote (`>`) và giữ đúng từng dòng thơ/thoại bằng 2 dấu cách cuối dòng hoặc từng dòng `>` riêng biệt, in nghiêng phần lời và tách dòng tác giả/nguồn trích dẫn:
    ```markdown
    > *CHORUS: Why do you cry out thus, unless at some vision of horror?*
    > *CASSANDRA: The house reeks of death and dripping blood.*
    >
    > — *Aeschylus, Agamemnon*
    ```
* **Đoạn văn (Paragraphs)**:
  * Chuẩn hóa khoảng trắng kép thành khoảng trắng đơn.
  * Giữ nguyên định dạng in nghiêng (`*...*`), in đậm (`**...**`) và dấu phân cảnh (`---` hoặc `* * *`).
  * Không tự ý rút gọn hay sửa nội dung gốc của tác giả.

### Lệnh chạy parser linh hoạt cho từng cấu trúc sách

Mỗi file EPUB có cấu trúc khác nhau (EPUB2 `toc.ncx`, EPUB3 `nav.xhtml`, mỗi chương là 1 file HTML riêng trong `spine`, hoặc toàn bộ sách gộp vào 1–2 file HTML không có mục lục). Trước khi tách thật, luôn chạy `--dry-run` để kiểm tra danh sách chương phát hiện được:

```bash
# 1. Xem trước cấu trúc chương sẽ tách (không ghi file)
python3 src/parsers/epub_parser.py \
  --input "books/<book-slug>/source/<file>.epub" \
  --output "books/<book-slug>/en" \
  --dry-run

# 2. Tách thật (chế độ auto tự chọn toc -> spine -> heading)
python3 src/parsers/epub_parser.py \
  --input "books/<book-slug>/source/<file>.epub" \
  --output "books/<book-slug>/en"
```

Các tùy chọn khi gặp sách có cấu trúc đặc biệt:
* `--split-by toc|spine|heading`: Ép chiến lược tách chương nếu `auto` nhận diện chưa đúng (ví dụ `--split-by spine` khi sách tách sẵn mỗi file là 1 chương, hoặc `--split-by heading` khi sách không có mục lục).
* `--heading-pattern "^(Chapter|Part|Prologue)\b"`: Dùng regex riêng để nhận diện tiêu đề chương khi tách theo `heading`.
* `--part-pattern`: Tùy chỉnh regex nhận diện tiêu đề Phần (`PART I`, `BOOK TWO`...).
* `--no-merge-paragraphs`: Tắt tính năng nối đoạn văn bị ngắt dòng ở giữa câu (dùng nếu EPUB gốc đã chuẩn sẵn, không phải convert từ PDF).
* `--no-epigraph-blockquote`: Không chuyển các đoạn in nghiêng đầu chương thành blockquote (nếu sách dùng chữ nghiêng đầu chương cho đoạn tóm tắt/hồi tưởng thay vì thơ/đề từ).
* `--no-images`: Tắt trích xuất hình ảnh (mặc định parser sẽ **giữ nguyên toàn bộ hình ảnh, cấu trúc thư mục ảnh và `<figure>/<figcaption>`** vào thư mục `books/<book-slug>/assets/` và chèn link tương đối `../assets/...` để cả `en/` lẫn `vi/` dùng chung).

*(Sau khi tách xong, luôn đọc kiểm tra nhanh một vài chương đầu/giữa/cuối để chắc chắn không bị sót chữ, vỡ thơ hay lệch ranh giới chương.)*

---

## Bước 3: Khởi tạo `meta.json` & `glossary.json`

1. Cập nhật `books/<book-slug>/meta.json`:
   * Tên sách, tác giả, thể loại (`fiction`, `non-fiction`, ...), giọng văn (`tone`), tổng số chương (`total_chapters`).
2. Điền các mục ban đầu vào `books/<book-slug>/glossary.json`:
   * `characters`: Tên nhân vật và cách gọi/xưng hô thống nhất.
   * `places`: Địa danh (quyết định giữ nguyên tiếng Anh hay Việt hóa).
   * `terms`: Thuật ngữ đặc biệt (ví dụ tiếng Lapine trong *Watership Down*: *hraka*, *elil*, *silflay*, *Owsla*...).
   * `style_rules`: Quy tắc xưng hô, nhịp văn, cách xử lý thơ/đề từ.

---

## Bước 4: Dịch từng chương sang tiếng Việt (`vi/`)

* **Tên file trùng khớp 1-1** với `en/` (ví dụ `en/01-the-notice-board.md` → `vi/01-the-notice-board.md`).
* **Đọc trước khi dịch**: Luôn đọc `meta.json` và `glossary.json` trước mỗi chương. Nếu gặp nhân vật/thuật ngữ mới xuất hiện lần đầu, cập nhật ngay vào `glossary.json`.
* **Giữ cấu trúc Markdown**: Tiêu đề, blockquote thơ/đề từ, dấu phân cảnh, số lượng và ranh giới đoạn văn phải khớp với bản `en/` để dễ đối chiếu khi đọc học tiếng Anh.
* **Không ghi đè nhầm**: Chương nào đã có trong `vi/` thì bỏ qua khi chạy lại pipeline, trừ khi truyền cờ `--force`.
* **Cập nhật tiến độ**: Sau khi xong mỗi chương, `translated_chapters` trong `meta.json` được cập nhật tự động.

### Lệnh chạy trình dịch (`src/translator/chapter_translator.py`)

Hỗ trợ 3 mức chia nhỏ khi dịch (mặc định là `chapter` — dịch trọn từng chương):

```bash
# Mặc định: dịch từng chương (giữ mạch văn tốt nhất)
python3 src/translator/chapter_translator.py --book books/watership-down --chapters 02 03

# Chọn preset phong cách dịch (hoặc khai báo "style_preset" trong meta.json)
# Các preset sẵn có trong prompts/styles/: literary-fiction, modern-fiction,
# eastern-fantasy, non-fiction, technical, learner-aligned
python3 src/translator/chapter_translator.py --book books/watership-down --chapters 02 --style-preset literary-fiction

# Dịch từng đoạn một (hữu ích với chương rất dài hoặc cần đối chiếu sát từng đoạn)
python3 src/translator/chapter_translator.py --book books/watership-down --chapters 02 --mode paragraph

# Dịch theo nhóm N đoạn (mặc định 5 đoạn/lần gọi, có truyền ngữ cảnh đoạn trước)
python3 src/translator/chapter_translator.py --book books/watership-down --chapters 02 --mode batch --batch-size 4

# Xem trước các chương chưa dịch mà không gọi API
python3 src/translator/chapter_translator.py --book books/watership-down --dry-run
```

---

## Bước 5: Xuất bản đọc & Ghi chú học tập (`bilingual/`)

* Có thể tạo thêm file ghi chú từ vựng/cấu trúc hay cho từng chương hoặc xuất bản đọc tổng hợp (Markdown / HTML / EPUB) vào `books/<book-slug>/bilingual/` để ôn tập sau khi đọc xong cặp `en/` → `vi/`.
