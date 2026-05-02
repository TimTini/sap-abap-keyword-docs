# SAP ABAP Keyword Documentation (Cloud) — bản lưu AI-ready

Nguồn công khai: [ABAP — Keyword Documentation](https://help.sap.com/doc/abapdocu_cp_index_htm/CLOUD/en-US/ABENABAP.html) (SAP Help Portal).

## Share qua Git

Repo này có thể **`git init`** riêng trong thư mục này và push lên GitHub/GitLab.

- **Đã ignore:** `output/` (mirror đầy đủ ~5000 trang, hàng trăm MB). Người nhận clone xong chạy `fetch_sap_abap_docs.py` để tạo lại corpus — tránh repo phình và vi phạm giới hạn host.
- **Được commit:** `scripts/`, `README.md`, `requirements.txt`, `SKILL.md`, `.gitignore`.
- Muốn **đính kèm toàn bộ `.md` trong git**: xóa hoặc sửa dòng `/output/` trong `.gitignore` (không khuyến nghị; cân nhắc Git LFS hoặc release tarball riêng).

**Skill cho AI:** đọc `SKILL.md` (copy vào `.cursor/skills/` hoặc `~/.agents/skills/` như trong file hướng dẫn).

## Cách hoạt động (tương tự `coupa-compass-integration-docs`)

- **`defaultJsonTree.js`**: file JavaScript chứa **toàn bộ cây chủ đề** (~5000+ URL). Script parse JSON bên trong và duyệt DFS để có TOC đầy đủ — đáng tin hơn “crawl link đệ quy” trên HTML (trang là UI5 SPA).
- **Mỗi trang `.html`**: nội dung đọc được nằm trong `var oModel = new sap.ui.model.json.JSONModel({ ... })` (các trường `breadcrumb*`, `par*`, `ul*`, `code*`). Script ghép các đoạn HTML đó thành một `<article>` giả lập rồi chuyển Markdown giống pipeline Coupa.

## Cấu trúc output

| Đường dẫn | Mô tả |
|-----------|--------|
| `scripts/fetch_sap_abap_docs.py` | Script tải + trích nội dung |
| `output/defaultJsonTree.js` | Bản copy file cây (tải khi chạy) |
| `output/raw-html/` | HTML gốc từng trang |
| `output/article-html/` | HTML đã ghép từ UI5 model |
| `output/markdown/` | Markdown + front matter |
| `output/text/` | Plain text |
| `output/toc.json`, `output/toc.md` | TOC từ cây |
| `output/manifest.json` | Manifest + lỗi (nếu có) |
| `output/documents.jsonl` | Một JSON/trang cho RAG |
| `output/all-docs.md` | Corpus Markdown gộp |

## Chạy

```powershell
pip install -r "E:\Documents\MyGitProject\sap-abap-keyword-docs\requirements.txt"
```

Toàn bộ site (~5000 trang, vài GB dữ liệu):

```powershell
python "E:\Documents\MyGitProject\sap-abap-keyword-docs\scripts\fetch_sap_abap_docs.py" `
  --output-dir "E:\Documents\MyGitProject\sap-abap-keyword-docs\output" `
  --workers 8
```

Chỉ thử vài trang:

```powershell
python "E:\Documents\MyGitProject\sap-abap-keyword-docs\scripts\fetch_sap_abap_docs.py" `
  --output-dir "E:\Documents\MyGitProject\sap-abap-keyword-docs\output" `
  --workers 4 `
  --limit 20
```

Đã có sẵn `defaultJsonTree.js` (ví dụ copy tay vào project):

```powershell
python "...\fetch_sap_abap_docs.py" --tree-path "E:\path\to\defaultJsonTree.js" --output-dir "...\output"
```

## Semantic search (giống Coupa)

Có thể tái sử dụng các script trong `coupa-compass-integration-docs/scripts/` (`build_semantic_index.py`, …) trỏ `--documents-jsonl` tới `output/documents.jsonl` của repo này.

## Trả lời ABAP có căn cứ (giảm bịa / lệch phiên bản)

1. **Cursor / agent:** dùng skill `.cursor/skills/sap-abap-keyword-docs/SKILL.md` và rule `13-sap-abap-grounded.mdc` (bật khi làm việc ABAP).
2. **Truy vấn nhanh (không cần GPU):**

```powershell
python "E:\Documents\MyGitProject\sap-abap-keyword-docs\scripts\query_abap_corpus.py" "DELETE itab" --top-k 5
python "E:\Documents\MyGitProject\sap-abap-keyword-docs\scripts\query_abap_corpus.py" --object ABAPSELECT_SINGLE
```

3. **Semantic (tùy chọn):** dùng `coupa-compass-integration-docs/scripts/build_semantic_index.py` với `--documents-jsonl` trỏ tới `output/documents.jsonl`, rồi `query_semantic_search.py`.

## Ghi chú

- Link trong nội dung thường là relative (`ABENFOO.html`); khi chuyển Markdown, chúng được resolve theo URL trang hiện tại.
- Nếu SAP đổi cấu trúc `JSONModel` hoặc đổi tên marker `var oModel = ...`, cần cập nhật `OMODEL_MARKER` và `_FIELD_RE` trong script.
