"""
Truy vấn cục bộ corpus ABAP đã mirror (documents.jsonl).

Chỉ dùng thư viện chuẩn: phù hợp chạy trước khi trả lời để lấy đoạn có căn cứ.

Ví dụ:
  python query_abap_corpus.py "SELECT SINGLE"
  python query_abap_corpus.py --object ABAPSELECT_SINGLE
  python query_abap_corpus.py "RAP behavior" --top-k 8 --json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


def tokenize(query: str) -> list[str]:
    parts = re.findall(r"[A-Za-z0-9_]+", query)
    return [p.lower() for p in parts if len(p) > 1]


def excerpt(text: str, terms: list[str], width: int = 320) -> str:
    low = text.lower()
    best_pos = -1
    for t in terms:
        if not t:
            continue
        pos = low.find(t)
        if pos != -1 and (best_pos == -1 or pos < best_pos):
            best_pos = pos
    if best_pos == -1:
        snippet = text[:width]
    else:
        start = max(0, best_pos - width // 4)
        snippet = text[start : start + width]
    snippet = re.sub(r"\s+", " ", snippet).strip()
    if len(snippet) > width:
        snippet = snippet[: width - 1] + "…"
    return snippet


def load_docs(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rows.append(json.loads(line))
    return rows


def search_keyword(
    docs: list[dict[str, Any]],
    terms: list[str],
    top_k: int,
) -> list[tuple[int, dict[str, Any]]]:
    if not terms:
        return []
    scored: list[tuple[int, dict[str, Any]]] = []
    for d in docs:
        body = (d.get("text") or "") + "\n" + (d.get("title") or "") + "\n" + (d.get("object") or "")
        low = body.lower()
        sc = sum(low.count(t) for t in terms)
        if sc > 0:
            scored.append((sc, d))
    scored.sort(key=lambda x: (-x[0], x[1].get("object", "")))
    return scored[:top_k]


def main() -> int:
    parser = argparse.ArgumentParser(description="Query mirrored ABAP Keyword Documentation corpus.")
    parser.add_argument(
        "query",
        nargs="?",
        default="",
        help="Từ khóa / cụm (tiếng Anh hoặc tên statement). Để trống nếu chỉ dùng --object.",
    )
    parser.add_argument(
        "--documents-jsonl",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "output" / "documents.jsonl",
        help="Đường dẫn documents.jsonl",
    )
    parser.add_argument("--object", default="", help="Lọc theo object ID (vd: ABAPSELECT_SINGLE, substring).")
    parser.add_argument("--top-k", type=int, default=8, help="Số kết quả tối đa.")
    parser.add_argument("--json", action="store_true", help="In JSON ra stdout.")
    args = parser.parse_args()

    path = args.documents_jsonl.resolve()
    if not path.exists():
        print(f"Không thấy corpus: {path}", file=sys.stderr)
        return 2

    docs = load_docs(path)

    if args.object.strip():
        sub = args.object.strip().upper()
        filtered = [d for d in docs if sub in (d.get("object") or "").upper()]
        if not filtered:
            print(f"Không có object khớp: {args.object}", file=sys.stderr)
            return 1
        docs_use = filtered[: max(1, args.top_k)]
        results = [(1, d) for d in docs_use]
    else:
        terms = tokenize(args.query)
        if not terms:
            print("Cần query hoặc --object.", file=sys.stderr)
            return 2
        results = search_keyword(docs, terms, args.top_k)

    out_rows: list[dict[str, Any]] = []
    terms = tokenize(args.query) if args.query else []

    for score, d in results:
        body_for_excerpt = d.get("text") or d.get("markdown") or ""
        row = {
            "score": score,
            "object": d.get("object"),
            "title": d.get("title"),
            "url": d.get("final_url") or d.get("url"),
            "markdown_path": d.get("markdown_path"),
            "capture_mode": d.get("capture_mode"),
            "excerpt": excerpt(str(body_for_excerpt), terms if terms else ["abap"]),
        }
        out_rows.append(row)

    if args.json:
        print(json.dumps(out_rows, ensure_ascii=False, indent=2))
        return 0

    print(f"Corpus: {path} ({len(docs)} docs)")
    if args.query:
        print(f"Query: {args.query!r} terms={tokenize(args.query)}")
    if args.object:
        print(f"Filter object: {args.object!r}")
    print()
    for i, row in enumerate(out_rows, 1):
        print(f"--- #{i} score={row['score']} ---")
        print(f"object:   {row['object']}")
        print(f"title:    {row['title']}")
        print(f"url:      {row['url']}")
        print(f"md:       {row['markdown_path']}")
        print(f"excerpt:  {row['excerpt']}")
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
