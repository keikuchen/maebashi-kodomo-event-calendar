"""
軽量な PDF テキスト抽出ユーティリティ。
- `pypdf` がインストールされている環境では `pypdf` を優先利用
- 未インストール環境（標準ライブラリのみの CI・ローカル環境）でも動作するよう、
  PDF のページコンテンツストリーム (`/Type /Page` -> `/Contents`) と
  フォント別 `/ToUnicode` CMap を解析する純粋 Python フォールバックを備える。
"""
from __future__ import annotations

import io
import re
import zlib


def _parse_pdf_objects(pdf_bytes: bytes) -> dict[int, bytes]:
    objs: dict[int, bytes] = {}
    for match in re.finditer(rb"(\d+)\s+\d+\s+obj\b(.*?)\bendobj\b", pdf_bytes, re.S):
        objs[int(match.group(1))] = match.group(2)
    return objs


def _extract_stream(obj_body: bytes) -> bytes:
    match = re.search(rb"stream\r?\n(.*?)\r?\nendstream", obj_body, re.S)
    if not match:
        return b""
    raw = match.group(1)
    header = obj_body[: match.start()]
    if b"/FlateDecode" in header:
        try:
            return zlib.decompress(raw)
        except Exception:
            return raw
    return raw


def _parse_tounicode_cmap(cmap_bytes: bytes) -> dict[int, str]:
    cmap: dict[int, str] = {}
    text = cmap_bytes.decode("latin1", errors="ignore")

    for block in re.findall(r"beginbfchar(.*?)endbfchar", text, re.S):
        for src_hex, dst_hex in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block):
            code = int(src_hex, 16)
            cmap[code] = bytes.fromhex(dst_hex).decode("utf-16-be", errors="ignore")

    for block in re.findall(r"beginbfrange(.*?)endbfrange", text, re.S):
        for line in block.splitlines():
            m_rng = re.match(
                r"\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>",
                line,
            )
            if m_rng:
                start = int(m_rng.group(1), 16)
                end = int(m_rng.group(2), 16)
                dst_start = int(m_rng.group(3), 16)
                for offset in range(end - start + 1):
                    cmap[start + offset] = chr(dst_start + offset)
            else:
                m_arr = re.match(
                    r"\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*\[(.*)\]",
                    line,
                )
                if m_arr:
                    start = int(m_arr.group(1), 16)
                    for idx, dst_hex in enumerate(re.findall(r"<([0-9A-Fa-f]+)>", m_arr.group(3))):
                        cmap[start + idx] = bytes.fromhex(dst_hex).decode("utf-16-be", errors="ignore")

    return cmap


def _unescape_pdf_literal(raw_literal: str) -> str:
    out: list[str] = []
    i = 0
    n = len(raw_literal)
    escape_map = {
        "n": "\n",
        "r": "\r",
        "t": "\t",
        "b": "\b",
        "f": "\f",
        "(": "(",
        ")": ")",
        "\\": "\\",
    }
    while i < n:
        ch = raw_literal[i]
        if ch == "\\" and i + 1 < n:
            nxt = raw_literal[i + 1]
            if nxt in escape_map:
                out.append(escape_map[nxt])
                i += 2
            elif nxt in "01234567":
                m_oct = re.match(r"[0-7]{1,3}", raw_literal[i + 1 : i + 4])
                if m_oct:
                    out.append(chr(int(m_oct.group(0), 8)))
                    i += 1 + len(m_oct.group(0))
                else:
                    i += 2
            elif nxt in "\r\n":
                # 行継続エスケープ
                i += 2
                if nxt == "\r" and i < n and raw_literal[i] == "\n":
                    i += 1
            else:
                out.append(nxt)
                i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _find_page_content_obj_nums(objs: dict[int, bytes]) -> list[int]:
    content_nums: list[int] = []
    for obj_num in sorted(objs.keys()):
        body = objs[obj_num]
        # `/Type /Page`（`/Type /Pages` は除外）を対象にする
        if not re.search(rb"/Type\s*/Page\b(?!s)", body):
            continue
        m_arr = re.search(rb"/Contents\s*\[([^\]]+)\]", body, re.S)
        if m_arr:
            for ref in re.findall(rb"(\d+)\s+\d+\s+R", m_arr.group(1)):
                content_nums.append(int(ref))
            continue
        m_single = re.search(rb"/Contents\s+(\d+)\s+\d+\s+R", body)
        if m_single:
            content_nums.append(int(m_single.group(1)))
    return content_nums


def _decode_content_stream(
    stream_bytes: bytes,
    font_name_cmaps: dict[str, dict[int, str]],
) -> list[str]:
    text = stream_bytes.decode("latin1", errors="ignore")
    lines: list[str] = []
    current_font = ""
    prev_y: float | None = None
    prev_x: float | None = None

    for bt in re.findall(r"BT(.*?)ET", text, re.S):
        # テキスト行列 Tm (a b c d e f Tm) から描画座標 (x, y) を取得して同一行の断片を結合
        m_tm = re.search(
            r"[\d.\-]+\s+[\d.\-]+\s+[\d.\-]+\s+[\d.\-]+\s+([\d.\-]+)\s+([\d.\-]+)\s+Tm",
            bt,
        )
        cur_x = float(m_tm.group(1)) if m_tm else None
        cur_y = float(m_tm.group(2)) if m_tm else None

        buf: list[str] = []
        i = 0
        n = len(bt)
        while i < n:
            ch = bt[i]
            if ch == "/":
                m_tf = re.match(r"/([A-Za-z0-9_+-]+)\s+[\d.\-]+\s+Tf", bt[i:])
                if m_tf:
                    current_font = m_tf.group(1)
                    i += len(m_tf.group(0))
                    continue
            if ch == "<" and i + 1 < n and bt[i + 1] != "<":
                end = bt.find(">", i + 1)
                if end != -1:
                    hx = re.sub(r"\s+", "", bt[i + 1 : end])
                    if hx and re.fullmatch(r"[0-9A-Fa-f]+", hx):
                        cmap = font_name_cmaps.get(current_font, {})
                        if len(hx) >= 4 and len(hx) % 4 == 0 and cmap:
                            for j in range(0, len(hx), 4):
                                buf.append(cmap.get(int(hx[j : j + 4], 16), ""))
                        elif len(hx) >= 2 and len(hx) % 2 == 0:
                            for j in range(0, len(hx), 2):
                                code = int(hx[j : j + 2], 16)
                                if code in cmap:
                                    buf.append(cmap[code])
                                elif 32 <= code <= 126:
                                    buf.append(chr(code))
                    i = end + 1
                    continue
            if ch == "(":
                depth = 1
                j = i + 1
                while j < n and depth > 0:
                    if bt[j] == "\\" and j + 1 < n:
                        j += 2
                        continue
                    if bt[j] == "(":
                        depth += 1
                    elif bt[j] == ")":
                        depth -= 1
                    j += 1
                lit = _unescape_pdf_literal(bt[i + 1 : j - 1])
                cmap = font_name_cmaps.get(current_font, {})
                if cmap:
                    for c in lit:
                        buf.append(cmap.get(ord(c), c))
                else:
                    buf.append(lit)
                i = j
                continue
            i += 1

        chunk = "".join(buf)
        if not chunk.strip():
            continue

        same_line = (
            lines
            and cur_y is not None
            and prev_y is not None
            and abs(cur_y - prev_y) <= 2.5
            and (prev_x is None or cur_x is None or cur_x >= prev_x - 2.0)
        )
        if same_line:
            lines[-1] = lines[-1] + chunk
        else:
            lines.append(chunk.strip())

        if cur_y is not None:
            prev_y = cur_y
        if cur_x is not None:
            prev_x = cur_x

    return [re.sub(r"[ \t]+", " ", line).strip() for line in lines if line.strip()]


def extract_pdf_text_pure_python(pdf_bytes: bytes) -> str:
    """標準ライブラリのみで PDF の全ページからテキストを抽出する"""
    objs = _parse_pdf_objects(pdf_bytes)
    if not objs:
        return ""

    # 1. フォントオブジェクト番号 -> ToUnicode CMap
    font_cmaps: dict[int, dict[int, str]] = {}
    for obj_num, body in objs.items():
        m_tu = re.search(rb"/ToUnicode\s+(\d+)\s+\d+\s+R", body)
        if m_tu:
            tu_num = int(m_tu.group(1))
            if tu_num in objs:
                font_cmaps[obj_num] = _parse_tounicode_cmap(_extract_stream(objs[tu_num]))

    # 2. リソース内のフォント名 (例: F1, F2, TT0) -> ToUnicode CMap
    font_name_cmaps: dict[str, dict[int, str]] = {}
    for body in objs.values():
        for m_font in re.finditer(rb"/([A-Za-z0-9_+-]+)\s+(\d+)\s+\d+\s+R", body):
            target = int(m_font.group(2))
            if target in font_cmaps:
                font_name_cmaps[m_font.group(1).decode("latin1")] = font_cmaps[target]

    # 3. ページコンテンツストリームのみを抽出（画像や埋め込みフォントバイナリは完全に無視）
    content_nums = _find_page_content_obj_nums(objs)
    all_lines: list[str] = []
    for num in content_nums:
        body = objs.get(num)
        if not body:
            continue
        stream_bytes = _extract_stream(body)
        if stream_bytes and b"BT" in stream_bytes:
            all_lines.extend(_decode_content_stream(stream_bytes, font_name_cmaps))

    return "\n".join(all_lines)


def extract_pdf_text(pdf_bytes: bytes) -> str:
    """PDF バイト列からテキストを抽出する（pypdf があれば利用し、なければ純粋 Python 実装にフォールバック）"""
    if not pdf_bytes:
        return ""
    try:
        import pypdf  # type: ignore

        reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
        pages_text = [page.extract_text() or "" for page in reader.pages]
        joined = "\n".join(t for t in pages_text if t.strip())
        if joined.strip():
            return joined
    except Exception:
        pass
    return extract_pdf_text_pure_python(pdf_bytes)
