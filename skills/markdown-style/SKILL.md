---
name: markdown-style
description: Quy tắc định dạng và văn phong chuẩn khi viết hoặc chỉnh sửa tài liệu Markdown (.md)
alwaysApply: false
globs: ["*.md"]
---

# Quy tắc viết Markdown

Khi tạo mới, chỉnh sửa hoặc định dạng bất kỳ file Markdown (`.md`) nào, bắt buộc tuân thủ các quy tắc sau:

1. **Khoảng cách trước danh sách:** Luôn thêm đúng 1 dòng trống phía trước mỗi danh sách liệt kê (cả bullet list `-`, `*` và numbered list `1.`).
2. **Kiểm soát in đậm:** Không bôi đen (`**...**`) tràn lan, vô tội vạ. Chỉ dùng in đậm cho từ khóa thực sự trọng tâm hoặc nhãn đầu mục.
3. **Không chèn giải thích tiếng Anh trong ngoặc đơn:** Tuyệt đối không viết theo kiểu chú thích từ gốc tiếng Anh trong ngoặc sau thuật ngữ tiếng Việt (ví dụ: không viết `bộ nhớ đệm (cache)` hay `hàm băm (hash function)`). Hãy dùng thẳng thuật ngữ chuẩn hoặc diễn đạt tự nhiên trong câu.
4. **Cú pháp tham chiếu tiêu đề (Heading Reference):** Khi cần tạo anchor hoặc tham chiếu đến một heading, luôn dùng cú pháp `{#custom-id}` ngay cuối dòng heading (ví dụ: `## Tổng quan {#tong-quan}`), không dùng thẻ HTML `<a name="...">` hay `<a id="...">`.
