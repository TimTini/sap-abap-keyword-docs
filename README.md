# SAP ABAP Keyword Documentation (Cloud) — mirror AI-ready

Tham khảo cùng pipeline với [`coupa-compass-integration-docs`](../coupa-compass-integration-docs): fetch → `documents.jsonl` → (tuỳ chọn) semantic index → query JSON cho agent.

**nguồn:** [ABAP Keyword Documentation — SAP Help (en-US)](https://help.sap.com/doc/abapdocu_cp_index_htm/CLOUD/en-US/ABENABAP.html)

---

## Kết quả (sau khi chạy fetch đầy đủ)

| Chỉ số | Giá trị điển hình |
|--------|-------------------|
| Topic trong cây (`defaultJsonTree.js`) | ~5280 |
| Trang tải OK | 5280 (0 lỗi HTTP trong lần chạy tham chiếu) |
| `capture_mode` | Gần hết `ui5_json_model`; có thể có vài `placeholder` (vd trang index đặc biệt) |

---

## Cấu trúc thư mục (giống Coupa)

| Đường dẫn | Mô tả |
|-----------|--------|
| `scripts/fetch_sap_abap_docs.py` | Tải toàn bộ topic + chuyển Markdown/HTML/text |
| `scripts/query_abap_corpus.py` | Tra cứu **keyword** trên `documents.jsonl` (không cần GPU) |
| `scripts/build_semantic_index.py` | Chunk + embedding → `output/semantic-search/` |
| `scripts/query_semantic_search.py` | Query semantic (định dạng người đọc) |
| `scripts/sap_abap_doc_search.py` | Query semantic — **JSON** cho agent (như `coupa_doc_search.py`) |
| `output/defaultJsonTree.js` | File cây (tải khi fetch) |
| `output/raw-html/` | HTML gốc từng trang |
| `output/article-html/` | HTML ghép từ UI5 model |
| `output/markdown/` | Markdown + front matter |
| `output/text/` | Plain text |
| `output/toc.json`, `output/toc.md` | TOC |
| `output/manifest.json` | Manifest |
| `output/documents.jsonl` | Một JSON/topic — ingest RAG |
| `output/all-docs.md` | Corpus gộp |
| `output/semantic-search/` | Sinh ra sau `build_semantic_index.py` (tuỳ chọn) |
| `SKILL.md` | Hướng dẫn agent trả lời có căn cứ |

---

## Cài đặt

**Tối thiểu (fetch + keyword search):**

```powershell
pip install -r requirements.txt
```

**Semantic (sau khi đã có `output/documents.jsonl`):**

```powershell
pip install -r requirements-semantic.txt
```

---

## Chạy mirror

Toàn bộ site (~5000 trang):

```powershell
python scripts/fetch_sap_abap_docs.py --output-dir output --workers 8
```

Thử nhanh:

```powershell
python scripts/fetch_sap_abap_docs.py --output-dir output --workers 4 --limit 20
```

---

## Tra cứu cho AI (không cần index)

```powershell
python scripts/query_abap_corpus.py "SELECT SINGLE" --top-k 8
python scripts/query_abap_corpus.py --object ABAPDELETE_ITAB
```

---

## Semantic search (local) — như Coupa

### 1) Build index

```powershell
python scripts/build_semantic_index.py `
  --documents-jsonl output/documents.jsonl `
  --output-dir output/semantic-search `
  --model sentence-transformers/all-MiniLM-L6-v2
```

Query tiếng Việt thường xuyên — build lại với model đa ngôn ngữ:

```powershell
python scripts/build_semantic_index.py --model-multilingual --output-dir output/semantic-search
```

Artifacts: `output/semantic-search/chunks.jsonl`, `embeddings.npy`, `index-meta.json`

### 2) Query (người đọc)

```powershell
python scripts/query_semantic_search.py "internal table delete row" --index-dir output/semantic-search --top-k 5
```

### 3) Query JSON (agent / Cursor / Claude / Codex)

```powershell
python scripts/sap_abap_doc_search.py "RAP behavior definition" --index-dir output/semantic-search --top-k 8
python scripts/sap_abap_doc_search.py "OData RAP" --format text --top-k 5
```

Có thể **thay** bằng script trong `coupa-compass-integration-docs` nếu đã quen — chỉ cần `--documents-jsonl` / `--index-dir` trỏ đúng file ABAP.

---

## Share qua Git

Xem mục đã mô tả trong repo: **`output/` thường gitignore** (mirror lớn). Người clone chạy lại `fetch_sap_abap_docs.py`.

**Skill:** `SKILL.md` — copy vào `.cursor/skills/sap-abap-keyword-docs/` hoặc `~/.agents/skills/`.

---

## Ghi chú kỹ thuật

- Trang SAP là UI5 SPA; nội dung trích từ `var oModel = new sap.ui.model.json.JSONModel({...})`.
- Danh sách URL đầy đủ từ `defaultJsonTree.js`, không phụ thuộc crawl link HTML.
- Nội dung SAP © SAP SE — dùng theo điều khoản SAP; repo này là tooling + mirror cục bộ.
