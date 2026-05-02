from __future__ import annotations

"""
Tải mirror tài liệu ABAP Keyword Documentation (SAP Help Portal - Cloud).

Nguồn URL gốc:
https://help.sap.com/doc/abapdocu_cp_index_htm/CLOUD/en-US/

Trang là UI5 SPA; nội dung chính nằm trong `var oModel = new sap.ui.model.json.JSONModel({...})`.
Danh sách đầy đủ các topic lấy từ `defaultJsonTree.js` (cùng thư mục) — đầy đủ hơn crawl link HTML.
"""

import argparse
import concurrent.futures
import hashlib
import html
import json
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urljoin

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

# --- markdown / HTML helpers -----------------------------------------------

DEFAULT_DOC_BASE = "https://help.sap.com/doc/abapdocu_cp_index_htm/CLOUD/en-US/"
TREE_JS_NAME = "defaultJsonTree.js"
OMODEL_MARKER = "var oModel = new sap.ui.model.json.JSONModel({"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def safe_filename_segment(segment: str) -> str:
    value = unquote(segment).strip()
    value = re.sub(r"[^A-Za-z0-9._()\-]+", "_", value)
    value = value.strip("._")
    return value or "_"


class TextExtractor(HTMLParser):
    def __init__(self, preserve_whitespace: bool = False) -> None:
        super().__init__(convert_charrefs=True)
        self.preserve_whitespace = preserve_whitespace
        self.parts: list[str] = []
        self.skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "svg", "noscript"}:
            self.skip_depth += 1
            return
        if self.skip_depth:
            return
        if tag == "br":
            self.parts.append("\n")
        elif tag in {"p", "div", "section", "article", "header", "footer", "aside"}:
            self.parts.append("\n\n")
        elif tag in {"li"}:
            self.parts.append("\n- ")
        elif tag in {"tr"}:
            self.parts.append("\n")
        elif tag in {"td", "th"}:
            self.parts.append("\t")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "svg", "noscript"} and self.skip_depth:
            self.skip_depth -= 1
            return
        if self.skip_depth:
            return
        if tag in {"p", "div", "section", "article", "header", "footer", "aside", "ul", "ol"}:
            self.parts.append("\n")
        elif tag in {"table"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self.skip_depth or not data:
            return
        if self.preserve_whitespace:
            self.parts.append(data)
            return
        text = re.sub(r"\s+", " ", data)
        if text:
            self.parts.append(text)

    def get_text(self) -> str:
        text = "".join(self.parts)
        if self.preserve_whitespace:
            text = text.replace("\r\n", "\n").replace("\r", "\n")
            text = re.sub(r"\n{3,}", "\n\n", text)
            return text.strip()
        text = re.sub(r"[ \t]+\n", "\n", text)
        text = re.sub(r"\n[ \t]+", "\n", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        text = re.sub(r" {2,}", " ", text)
        return text.strip()


def html_to_text(fragment: str, preserve_whitespace: bool = False) -> str:
    parser = TextExtractor(preserve_whitespace=preserve_whitespace)
    parser.feed(fragment)
    parser.close()
    return parser.get_text()


def strip_tags(fragment: str) -> str:
    return html_to_text(fragment, preserve_whitespace=False)


def _code_inline_markdown(m: re.Match[str]) -> str:
    inner = strip_tags(m.group(1)).replace("`", "\\`")
    return f"`{inner}`"


def html_table_to_markdown(table_html: str, base_url: str) -> str:
    rows = re.findall(r"<tr\b[^>]*>(.*?)</tr>", table_html, flags=re.IGNORECASE | re.DOTALL)
    parsed_rows: list[list[str]] = []
    header_row_index: int | None = None

    for row_html in rows:
        cells = re.findall(r"<(th|td)\b[^>]*>(.*?)</(?:th|td)>", row_html, flags=re.IGNORECASE | re.DOTALL)
        if not cells:
            continue
        parsed_row: list[str] = []
        has_header = False
        for cell_tag, cell_html in cells:
            cell_text = inline_html_to_markdown(cell_html, base_url)
            cell_text = cell_text.replace("|", r"\|").replace("\n", "<br>")
            parsed_row.append(cell_text.strip())
            if cell_tag.lower() == "th":
                has_header = True
        if has_header and header_row_index is None:
            header_row_index = len(parsed_rows)
        parsed_rows.append(parsed_row)

    if not parsed_rows:
        return ""

    max_columns = max(len(row) for row in parsed_rows)
    for row in parsed_rows:
        while len(row) < max_columns:
            row.append("")

    if header_row_index is None:
        header = parsed_rows[0]
        body_rows = parsed_rows[1:]
    else:
        header = parsed_rows[header_row_index]
        body_rows = parsed_rows[:header_row_index] + parsed_rows[header_row_index + 1 :]

    table_lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(["---"] * max_columns) + " |",
    ]
    for row in body_rows:
        table_lines.append("| " + " | ".join(row) + " |")
    return "\n".join(table_lines)


def inline_html_to_markdown(fragment: str, base_url: str) -> str:
    text = fragment
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    text = re.sub(
        r"<img\b([^>]*?)src=\"([^\"]+)\"([^>]*?)>",
        lambda m: _image_to_markdown(m.group(0), m.group(2), base_url),
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    text = re.sub(
        r"<a\b([^>]*?)href=\"([^\"]+)\"([^>]*)>(.*?)</a>",
        lambda m: _link_to_markdown(m.group(4), m.group(2), base_url),
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    text = re.sub(r"<code\b[^>]*>(.*?)</code>", _code_inline_markdown, text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"</?(strong|b)\b[^>]*>", "**", text, flags=re.IGNORECASE)
    text = re.sub(r"</?(em|i)\b[^>]*>", "*", text, flags=re.IGNORECASE)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</?span\b[^>]*>", "", text, flags=re.IGNORECASE)
    text = re.sub(r"</?sup\b[^>]*>", "", text, flags=re.IGNORECASE)
    text = re.sub(r"</?sub\b[^>]*>", "", text, flags=re.IGNORECASE)
    text = strip_tags(text)
    text = re.sub(r"\n{2,}", "\n", text)
    text = re.sub(r" {2,}", " ", text)
    return text.strip()


def article_html_to_markdown(article_html: str, base_url: str) -> str:
    text = article_html.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)

    placeholders: dict[str, str] = {}

    def stash(value: str) -> str:
        key = f"@@BLOCK_{len(placeholders)}@@"
        placeholders[key] = value.strip("\n")
        return f"\n\n{key}\n\n"

    def replace_pre(match: re.Match[str]) -> str:
        inner = re.sub(r"</?code\b[^>]*>", "", match.group(1), flags=re.IGNORECASE)
        code_text = html_to_text(inner, preserve_whitespace=True)
        fenced = "```text\n" + code_text.strip("\n") + "\n```"
        return stash(fenced)

    def replace_table(match: re.Match[str]) -> str:
        markdown = html_table_to_markdown(match.group(1), base_url)
        return stash(markdown or "")

    text = re.sub(r"<pre\b[^>]*>(.*?)</pre>", replace_pre, text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<table\b[^>]*>(.*?)</table>", replace_table, text, flags=re.IGNORECASE | re.DOTALL)

    text = re.sub(
        r"<img\b([^>]*?)src=\"([^\"]+)\"([^>]*?)>",
        lambda m: _image_to_markdown(m.group(0), m.group(2), base_url),
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    text = re.sub(
        r"<a\b([^>]*?)href=\"([^\"]+)\"([^>]*)>(.*?)</a>",
        lambda m: _link_to_markdown(m.group(4), m.group(2), base_url),
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    for level in range(6, 0, -1):
        pattern = rf"<h{level}\b[^>]*>(.*?)</h{level}>"
        text = re.sub(
            pattern,
            lambda m, lvl=level: "\n\n" + ("#" * lvl) + " " + inline_html_to_markdown(m.group(1), base_url) + "\n\n",
            text,
            flags=re.IGNORECASE | re.DOTALL,
        )

    text = re.sub(r"<blockquote\b[^>]*>(.*?)</blockquote>", lambda m: "\n\n> " + strip_tags(m.group(1)).replace("\n", "\n> ") + "\n\n", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<li\b[^>]*>", "\n- ", text, flags=re.IGNORECASE)
    text = re.sub(r"</li>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</?(ul|ol)\b[^>]*>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</?(p|div|section|article|header|footer|aside|nav)\b[^>]*>", "\n\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<code\b[^>]*>(.*?)</code>", _code_inline_markdown, text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"</?(strong|b)\b[^>]*>", "**", text, flags=re.IGNORECASE)
    text = re.sub(r"</?(em|i)\b[^>]*>", "*", text, flags=re.IGNORECASE)
    text = re.sub(r"<hr\b[^>]*>", "\n\n---\n\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</?(tbody|thead|tfoot|tr|td|th)\b[^>]*>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)

    for key, value in placeholders.items():
        text = text.replace(key, value)

    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n[ \t]+", "\n", text)
    text = re.sub(r"(?m)^-\s*\n\s*", "- ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r" {2,}", " ", text)
    return text.strip() + "\n"


def _link_to_markdown(label_html: str, href: str, base_url: str) -> str:
    label = inline_html_to_markdown(label_html, base_url)
    url = urljoin(base_url, html.unescape(href))
    if not label:
        return url
    return f"[{label}]({url})"


def _image_to_markdown(tag_html: str, src: str, base_url: str) -> str:
    alt_match = re.search(r'alt="([^"]*)"', tag_html, flags=re.IGNORECASE)
    alt = html.unescape(alt_match.group(1)) if alt_match else ""
    url = urljoin(base_url, html.unescape(src))
    return f"![{alt}]({url})"


# --- SAP-specific -----------------------------------------------------------


def find_matching_brace(s: str, open_idx: int) -> int:
    if open_idx >= len(s) or s[open_idx] != "{":
        return -1
    depth = 0
    i = open_idx
    in_str = False
    esc = False
    while i < len(s):
        c = s[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
            i += 1
            continue
        if c == '"':
            in_str = True
            i += 1
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def decode_js_string_body(s: str) -> str:
    """Giải nén literal JS trong model (không dùng unicode_escape để tránh cảnh báo với \\ lạ)."""

    def sub_u(m: re.Match[str]) -> str:
        return chr(int(m.group(1), 16))

    t = re.sub(r"\\u([0-9a-fA-F]{4})", sub_u, s)
    return (
        t.replace("\\n", "\n")
        .replace("\\r", "\r")
        .replace("\\t", "\t")
        .replace('\\"', '"')
        .replace("\\\\", "\\")
    )


def extract_page_title(html_text: str) -> str:
    m = re.search(r"<title>\s*([^<]+?)\s*\|\s*ABAP Keyword Documentation\s*</title>", html_text, re.IGNORECASE)
    if m:
        return normalize_whitespace(html.unescape(m.group(1)))
    m2 = re.search(r"<title>\s*([^<]+?)\s*</title>", html_text, re.IGNORECASE)
    if m2:
        return normalize_whitespace(html.unescape(m2.group(1)))
    return ""


_FIELD_RE = re.compile(
    r"\b(breadcrumb\d+|par\d+|ul\d+|code\d+)\s*:\s*\"((?:\\.|[^\"\\])*)\"",
    re.DOTALL,
)


def extract_ui5_model_fields(html_text: str) -> tuple[str | None, list[tuple[str, str]]]:
    pos = html_text.find(OMODEL_MARKER)
    if pos == -1:
        return None, []
    brace_open = pos + len(OMODEL_MARKER) - 1
    brace_close = find_matching_brace(html_text, brace_open)
    if brace_close == -1:
        return None, []
    inner = html_text[brace_open + 1 : brace_close]
    ordered: list[tuple[str, str]] = []
    for m in _FIELD_RE.finditer(inner):
        key, raw = m.group(1), m.group(2)
        ordered.append((key, decode_js_string_body(raw)))
    return inner, ordered


def build_article_from_model(title: str, fields: list[tuple[str, str]], page_url: str) -> str:
    parts: list[str] = [
        '<article id="sap-abap-doc-model">',
        f"<h1>{html.escape(title)}</h1>",
        f'<p><em>Source:</em> <a href="{html.escape(page_url)}">{html.escape(page_url)}</a></p>',
    ]
    for key, fragment in fields:
        if not fragment or not fragment.strip():
            continue
        parts.append(f"<!-- field:{html.escape(key)} -->")
        parts.append(f"<div class=\"sap-field-{html.escape(key)}\">")
        parts.append(fragment)
        parts.append("</div>")
    parts.append("</article>")
    return "\n".join(parts)


def build_placeholder_article(title: str, source_url: str, final_url: str, reason: str) -> str:
    safe_title = html.escape(title)
    return "\n".join(
        [
            '<article id="placeholder-generated">',
            f"<h1>{safe_title}</h1>",
            f"<p>{html.escape(reason)}</p>",
            f'<p><strong>URL:</strong> <a href="{html.escape(source_url)}">{html.escape(source_url)}</a></p>',
            (
                f'<p><strong>Final URL:</strong> <a href="{html.escape(final_url)}">{html.escape(final_url)}</a></p>'
                if final_url != source_url
                else ""
            ),
            "</article>",
        ]
    )


def parse_default_json_tree(js_text: str) -> dict[str, Any]:
    marker = "var jsonObj = "
    if marker not in js_text:
        raise ValueError("Không tìm thấy var jsonObj trong defaultJsonTree.js")
    tail = js_text.split(marker, 1)[1]
    json_blob = tail.rsplit(";return jsonObj", 1)[0].strip()
    if json_blob.endswith(";"):
        json_blob = json_blob[:-1].strip()
    return json.loads(json_blob)


def flatten_toc_items(tree_root: dict[str, Any], base_url: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []

    def walk(node: dict[str, Any], trail: list[str]) -> None:
        name = (node.get("name") or "").strip()
        next_trail = trail + [name] if name else list(trail)
        obj = node.get("object")
        if obj:
            obj_s = str(obj).strip()
            url = urljoin(base_url, f"{obj_s}.html")
            items.append(
                {
                    "title": name or obj_s,
                    "object": obj_s,
                    "url": url,
                    "toc_path": next_trail,
                    "depth": len(next_trail) - 1,
                }
            )
        for ch in node.get("children") or []:
            walk(ch, next_trail)

    walk(tree_root, [])
    return items


def yaml_quote(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def make_front_matter(item: dict[str, Any], fetched_at: str, status_code: int, title: str, final_url: str) -> str:
    lines = [
        "---",
        f"title: {yaml_quote(title)}",
        f"url: {yaml_quote(item['url'])}",
        f"object: {yaml_quote(item['object'])}",
        f"final_url: {yaml_quote(final_url)}",
        f"status_code: {status_code}",
        f"fetched_at: {yaml_quote(fetched_at)}",
        "toc_path:",
    ]
    for part in item["toc_path"]:
        lines.append(f"  - {yaml_quote(part)}")
    lines.append("---")
    return "\n".join(lines)


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def build_session() -> requests.Session:
    retry = Retry(
        total=5,
        backoff_factor=1,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("HEAD", "GET", "OPTIONS"),
    )
    adapter = HTTPAdapter(max_retries=retry, pool_connections=16, pool_maxsize=16)
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": (
                "Mozilla/5.0 (compatible; SAP-ABAP-Doc-Mirror/1.0; "
                "+https://help.sap.com/doc/abapdocu_cp_index_htm/)"
            ),
            "Accept-Language": "en-US,en;q=0.9",
        }
    )
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


@dataclass
class FetchResult:
    index: int
    url: str
    title: str
    object: str
    toc_path: list[str]
    relative_stem: str
    status_code: int
    final_url: str
    fetched_at: str
    raw_html_path: str
    article_html_path: str
    markdown_path: str
    text_path: str
    content_sha1: str
    article_sha1: str
    markdown_chars: int
    text_chars: int
    capture_mode: str
    error: str | None = None


def relative_stem_for_url(url: str, index: int, obj: str, collisions: dict[str, str]) -> str:
    slug = safe_filename_segment(obj)[:56] or f"doc-{index:04d}"
    stem = f"{index:04d}-{slug}"
    existing = collisions.get(stem)
    if existing and existing != url:
        suffix = hashlib.sha1(url.encode("utf-8")).hexdigest()[:8]
        stem = f"{index:04d}-{slug}__{suffix}"
    collisions[stem] = url
    return stem


def fetch_one(
    item: dict[str, Any],
    output_dir: Path,
    index: int,
    session: requests.Session,
) -> FetchResult:
    fetched_at = utc_now_iso()
    response = session.get(item["url"], timeout=90)
    response.raise_for_status()
    response.encoding = response.encoding or "utf-8"
    html_text = response.text
    final_url = response.url

    extracted_title = extract_page_title(html_text)
    title = extracted_title or item["title"]
    _inner, fields = extract_ui5_model_fields(html_text)

    if fields:
        article_html = build_article_from_model(title, fields, final_url)
        capture_mode = "ui5_json_model"
    else:
        capture_mode = "placeholder"
        article_html = build_placeholder_article(
            title or item["title"],
            item["url"],
            final_url,
            "Không trích được khối var oModel JSONModel hoặc không có trường par/ul/code/breadcrumb.",
        )

    markdown_body = article_html_to_markdown(article_html, final_url)
    text_body = html_to_text(article_html, preserve_whitespace=False) + "\n"
    front_matter = make_front_matter(item, fetched_at, response.status_code, title, final_url)
    markdown_document = front_matter + "\n\n" + markdown_body

    relative = Path(item["relative_stem"])
    raw_html_path = output_dir / "raw-html" / relative.with_suffix(".html")
    article_html_path = output_dir / "article-html" / relative.with_suffix(".html")
    markdown_path = output_dir / "markdown" / relative.with_suffix(".md")
    text_path = output_dir / "text" / relative.with_suffix(".txt")

    write_text(raw_html_path, html_text)
    write_text(article_html_path, article_html)
    write_text(markdown_path, markdown_document)
    write_text(text_path, text_body)

    return FetchResult(
        index=index,
        url=item["url"],
        title=title,
        object=item["object"],
        toc_path=item["toc_path"],
        relative_stem=item["relative_stem"],
        status_code=response.status_code,
        final_url=final_url,
        fetched_at=fetched_at,
        raw_html_path=str(raw_html_path.relative_to(output_dir)),
        article_html_path=str(article_html_path.relative_to(output_dir)),
        markdown_path=str(markdown_path.relative_to(output_dir)),
        text_path=str(text_path.relative_to(output_dir)),
        content_sha1=hashlib.sha1(html_text.encode("utf-8")).hexdigest(),
        article_sha1=hashlib.sha1(article_html.encode("utf-8")).hexdigest(),
        markdown_chars=len(markdown_document),
        text_chars=len(text_body),
        capture_mode=capture_mode,
    )


def build_combined_corpus(results: list[FetchResult], output_dir: Path) -> str:
    lines = [
        "# SAP ABAP Keyword Documentation (Cloud) — corpus",
        "",
        f"- Generated at: {utc_now_iso()}",
        f"- Document count: {len(results)}",
        "",
    ]
    for result in results:
        markdown_path = output_dir / result.markdown_path
        markdown_text = markdown_path.read_text(encoding="utf-8")
        body = re.sub(r"^---\n.*?\n---\n+", "", markdown_text, flags=re.DOTALL)
        lines.extend(
            [
                "---",
                "",
                f"## {result.index:04d}. {result.title}",
                "",
                f"- URL: {result.url}",
                f"- Object: {result.object}",
                f"- Capture mode: {result.capture_mode}",
                f"- TOC Path: {' > '.join(result.toc_path)}",
                f"- Markdown file: `{result.markdown_path}`",
                "",
                body.strip(),
                "",
            ]
        )
    return "\n".join(lines).strip() + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Mirror SAP ABAP Keyword Documentation (Cloud) từ defaultJsonTree.js + UI5 model."
    )
    parser.add_argument(
        "--base-url",
        default=DEFAULT_DOC_BASE,
        help="Thư mục en-US trên SAP Help (phải kết thúc bằng /).",
    )
    parser.add_argument(
        "--output-dir",
        default=str(Path(__file__).resolve().parents[1] / "output"),
        help="Thư mục output.",
    )
    parser.add_argument("--workers", type=int, default=8, help="Số luồng tải song song.")
    parser.add_argument("--limit", type=int, default=0, help="Giới hạn số trang (0 = không giới hạn).")
    parser.add_argument(
        "--tree-path",
        default="",
        help="Đường dẫn local tới defaultJsonTree.js đã tải (bỏ qua HTTP nếu có).",
    )
    args = parser.parse_args()

    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    base_url = args.base_url
    if not base_url.endswith("/"):
        base_url += "/"

    tree_url = urljoin(base_url, TREE_JS_NAME)
    if args.tree_path:
        js_text = Path(args.tree_path).read_text(encoding="utf-8")
    else:
        sess = build_session()
        r = sess.get(tree_url, timeout=120)
        r.raise_for_status()
        r.encoding = r.encoding or "utf-8"
        js_text = r.text
        write_text(output_dir / TREE_JS_NAME, js_text)

    tree_obj = parse_default_json_tree(js_text)
    roots = tree_obj.get("TreeElements") or []
    if not roots:
        raise RuntimeError("TreeElements rỗng.")

    toc_items = flatten_toc_items(roots[0], base_url)
    if args.limit and args.limit > 0:
        toc_items = toc_items[: args.limit]

    collisions: dict[str, str] = {}
    for idx, item in enumerate(toc_items, start=1):
        item["index"] = idx
        item["relative_stem"] = relative_stem_for_url(item["url"], idx, item["object"], collisions)

    write_json(
        output_dir / "toc.json",
        {
            "generated_at": utc_now_iso(),
            "base_url": base_url,
            "tree_source": tree_url,
            "count": len(toc_items),
            "items": toc_items,
        },
    )

    lines = ["# SAP ABAP Keyword Documentation — TOC", ""]
    for it in toc_items:
        indent = "  " * max(0, it.get("depth", 0))
        lines.append(f"{indent}- [{it['title']}]({it['url']}) (`{it['object']}`)")
    lines.append("")
    write_text(output_dir / "toc.md", "\n".join(lines))

    results: list[FetchResult] = []
    errors: list[dict[str, Any]] = []

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as executor:
        future_map: dict[concurrent.futures.Future[FetchResult], tuple[int, dict[str, Any], requests.Session]] = {}
        for index, item in enumerate(toc_items, start=1):
            session = build_session()
            future = executor.submit(fetch_one, item, output_dir, index, session)
            future_map[future] = (index, item, session)

        for future in concurrent.futures.as_completed(future_map):
            index, item, session = future_map[future]
            try:
                result = future.result()
                results.append(result)
                print(f"[{result.index:04d}/{len(toc_items):04d}] OK {result.object} {result.capture_mode}")
            except Exception as exc:  # noqa: BLE001
                errors.append(
                    {
                        "index": index,
                        "url": item["url"],
                        "object": item.get("object"),
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                )
                print(f"[{index:04d}/{len(toc_items):04d}] ERR {item.get('url')} :: {exc}")
            finally:
                session.close()

    results.sort(key=lambda r: r.index)

    documents_jsonl_path = output_dir / "documents.jsonl"
    with documents_jsonl_path.open("w", encoding="utf-8") as handle:
        for result in results:
            markdown_text = (output_dir / result.markdown_path).read_text(encoding="utf-8")
            text_body = (output_dir / result.text_path).read_text(encoding="utf-8")
            handle.write(
                json.dumps(
                    {
                        "index": result.index,
                        "title": result.title,
                        "object": result.object,
                        "url": result.url,
                        "final_url": result.final_url,
                        "toc_path": result.toc_path,
                        "status_code": result.status_code,
                        "fetched_at": result.fetched_at,
                        "capture_mode": result.capture_mode,
                        "markdown_path": result.markdown_path,
                        "text_path": result.text_path,
                        "article_html_path": result.article_html_path,
                        "raw_html_path": result.raw_html_path,
                        "markdown": markdown_text,
                        "text": text_body,
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )

    write_text(output_dir / "all-docs.md", build_combined_corpus(results, output_dir))

    manifest = {
        "generated_at": utc_now_iso(),
        "base_url": base_url,
        "tree_js": TREE_JS_NAME,
        "requested_count": len(toc_items),
        "success_count": len(results),
        "failure_count": len(errors),
        "documents_jsonl": str(documents_jsonl_path.relative_to(output_dir)),
        "combined_markdown": "all-docs.md",
        "results": [result.__dict__ for result in results],
        "errors": errors,
    }
    write_json(output_dir / "manifest.json", manifest)

    print(f"Done. OK={len(results)} errors={len(errors)} output={output_dir}")
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
