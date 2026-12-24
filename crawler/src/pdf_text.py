"""
軽量な PDF テキスト＆座標付きスパン抽出ユーティリティ。
- `pypdf` がインストールされている環境では `extract_pdf_text` で `pypdf` を優先利用
- 未インストール環境（標準ライブラリのみの CI・ローカル環境）でも動作するよう、
  PDF 1.5+ の圧縮オブジェクトストリーム (`/ObjStm`) 展開、ページ単位の `/Contents` 配列結合、
  フォント別 `/ToUnicode` CMap、およびテキスト行列 (`Tm` / `Td` / `TD` / `T*`) を解析する
  純粋 Python 実装を備える。
"""
from __future__ import annotations

import io
import re
import zlib


def _parse_pdf_objects(pdf_bytes: bytes) -> dict[int, bytes]:
    objs: dict[int, bytes] = {}
    for match in re.finditer(rb"(\d+)\s+\d+\s+obj\b(.*?)\bendobj\b", pdf_bytes, re.S):
        objs[int(match.group(1))] = match.group(2)

    # PDF 1.5+ の圧縮オブジェクトストリーム (/Type /ObjStm) を展開して統合
    for body in list(objs.values()):
        if not re.search(rb"/Type\s*/ObjStm\b", body):
            continue
        m_n = re.search(rb"/N\s+(\d+)", body)
        m_first = re.search(rb"/First\s+(\d+)", body)
        if not (m_n and m_first):
            continue
        n_count = int(m_n.group(1))
        first = int(m_first.group(1))
        raw = _extract_stream(body)
        if not raw or first > len(raw):
            continue
        try:
            header_nums = [int(tok) for tok in raw[:first].decode("latin1").split()]
        except ValueError:
            continue
        pair_count = min(n_count, len(header_nums) // 2)
        pairs = [(header_nums[i * 2], header_nums[i * 2 + 1]) for i in range(pair_count)]
        content_part = raw[first:]
        for idx, (sub_num, off) in enumerate(pairs):
            end_off = pairs[idx + 1][1] if idx + 1 < len(pairs) else len(content_part)
            if sub_num not in objs and 0 <= off <= end_off <= len(content_part):
                objs[sub_num] = content_part[off:end_off]

    return objs


def _extract_stream(obj_body: bytes) -> bytes:
    match = re.search(rb"stream\r?\n(.*?)\r?\n?endstream", obj_body, re.S)
    if not match:
        return b""
    raw = match.group(1)
    header = obj_body[: match.start()]
    if b"/FlateDecode" in header:
        try:
            return zlib.decompress(raw)
        except Exception:
            try:
                return zlib.decompress(raw.rstrip(b"\r\n"))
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


def _find_page_content_groups(objs: dict[int, bytes]) -> list[list[int]]:
    """各 `/Type /Page` ごとに `/Contents` ストリーム番号のリストを返す"""
    page_groups: list[list[int]] = []
    for obj_num in sorted(objs.keys()):
        body = objs[obj_num]
        # `/Type /Page`（`/Type /Pages` は除外）を対象にする
        if not re.search(rb"/Type\s*/Page\b(?!s)", body):
            continue
        m_arr = re.search(rb"/Contents\s*\[([^\]]+)\]", body, re.S)
        if m_arr:
            refs = [int(ref) for ref in re.findall(rb"(\d+)\s+\d+\s+R", m_arr.group(1))]
            if refs:
                page_groups.append(refs)
            continue
        m_single = re.search(rb"/Contents\s+(\d+)\s+\d+\s+R", body)
        if m_single:
            page_groups.append([int(m_single.group(1))])
    return page_groups


def _decode_hex_token(hx: str, cmap: dict[int, str]) -> str:
    clean = re.sub(r"\s+", "", hx)
    if not clean or not re.fullmatch(r"[0-9A-Fa-f]+", clean):
        return ""
    out: list[str] = []
    if len(clean) >= 4 and len(clean) % 4 == 0 and cmap:
        for j in range(0, len(clean), 4):
            out.append(cmap.get(int(clean[j : j + 4], 16), ""))
    elif len(clean) >= 2 and len(clean) % 2 == 0:
        for j in range(0, len(clean), 2):
            code = int(clean[j : j + 2], 16)
            if code in cmap:
                out.append(cmap[code])
            elif 32 <= code <= 126:
                out.append(chr(code))
    return "".join(out)


def _decode_literal_token(raw_lit: str, cmap: dict[int, str]) -> str:
    lit = _unescape_pdf_literal(raw_lit)
    if not cmap:
        return lit
    return "".join(cmap.get(ord(c), c) for c in lit)


def _tokenize_bt_block(bt: str) -> list[tuple[str, str]]:
    """
    BT..ET ブロック内を PDF トークン列へ分解する。
    returns: list of (kind, value) where kind in {"name", "hex", "lit", "array", "num", "op"}
    """
    tokens: list[tuple[str, str]] = []
    i = 0
    n = len(bt)
    while i < n:
        ch = bt[i]
        if ch in " \t\r\n\f\x00":
            i += 1
            continue
        if ch == "%":
            nl = bt.find("\n", i)
            i = n if nl == -1 else nl + 1
            continue
        if ch == "<":
            if i + 1 < n and bt[i + 1] == "<":
                # 辞書 << ... >> はスキップ
                depth = 1
                j = i + 2
                while j < n - 1 and depth > 0:
                    if bt[j : j + 2] == "<<":
                        depth += 1
                        j += 2
                    elif bt[j : j + 2] == ">>":
                        depth -= 1
                        j += 2
                    else:
                        j += 1
                i = j
                continue
            end = bt.find(">", i + 1)
            if end == -1:
                break
            tokens.append(("hex", bt[i + 1 : end]))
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
            tokens.append(("lit", bt[i + 1 : j - 1]))
            i = j
            continue
        if ch == "[":
            # 配列 [...] を丸ごと切り出す（内部の (...) に含まれる ] を考慮）
            j = i + 1
            in_lit_depth = 0
            while j < n:
                c = bt[j]
                if in_lit_depth > 0:
                    if c == "\\" and j + 1 < n:
                        j += 2
                        continue
                    if c == "(":
                        in_lit_depth += 1
                    elif c == ")":
                        in_lit_depth -= 1
                else:
                    if c == "(":
                        in_lit_depth = 1
                    elif c == "]":
                        break
                j += 1
            tokens.append(("array", bt[i + 1 : j]))
            i = j + 1
            continue
        if ch == "/":
            j = i + 1
            while j < n and bt[j] not in " \t\r\n\f<>()[]{}/%":
                j += 1
            tokens.append(("name", bt[i + 1 : j]))
            i = j
            continue
        j = i
        while j < n and bt[j] not in " \t\r\n\f<>()[]{}/%":
            j += 1
        word = bt[i:j]
        if re.fullmatch(r"[+\-]?(?:\d+(?:\.\d*)?|\.\d+)", word):
            tokens.append(("num", word))
        else:
            tokens.append(("op", word))
        i = j
    return tokens


def _decode_tj_array(array_body: str, cmap: dict[int, str]) -> str:
    parts: list[str] = []
    for kind, val in _tokenize_bt_block(array_body):
        if kind == "hex":
            parts.append(_decode_hex_token(val, cmap))
        elif kind == "lit":
            parts.append(_decode_literal_token(val, cmap))
    return "".join(parts)


def _decode_content_spans(
    stream_bytes: bytes,
    font_name_cmaps: dict[str, dict[int, str]],
) -> list[tuple[float, float, str]]:
    """
    ページコンテンツストリームから `(x, y, text)` の座標付きスパン一覧を抽出する。
    `Tm` / `Td` / `TD` / `TL` / `T*` のテキスト行列を追跡し、表形式 PDF の列・行位置を正確に復元する。
    """
    text = stream_bytes.decode("latin1", errors="ignore")
    spans: list[tuple[float, float, str]] = []
    current_font = ""

    for bt in re.findall(r"\bBT\b(.*?)\bET\b", text, re.S):
        tlm = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
        tm = list(tlm)
        leading = 0.0
        operands: list[tuple[str, str]] = []

        for kind, val in _tokenize_bt_block(bt):
            if kind != "op":
                operands.append((kind, val))
                continue

            if val == "Tf":
                if len(operands) >= 2 and operands[-2][0] == "name":
                    current_font = operands[-2][1]
            elif val == "Tm":
                if len(operands) >= 6:
                    try:
                        nums = [float(operands[-6 + k][1]) for k in range(6)]
                        tlm = nums
                        tm = list(nums)
                    except ValueError:
                        pass
            elif val in ("Td", "TD"):
                if len(operands) >= 2:
                    try:
                        tx = float(operands[-2][1])
                        ty = float(operands[-1][1])
                        if val == "TD":
                            leading = -ty
                        new_e = tlm[0] * tx + tlm[2] * ty + tlm[4]
                        new_f = tlm[1] * tx + tlm[3] * ty + tlm[5]
                        tlm = [tlm[0], tlm[1], tlm[2], tlm[3], new_e, new_f]
                        tm = list(tlm)
                    except ValueError:
                        pass
            elif val == "TL":
                if operands:
                    try:
                        leading = float(operands[-1][1])
                    except ValueError:
                        pass
            elif val == "T*":
                new_e = tlm[2] * (-leading) + tlm[4]
                new_f = tlm[3] * (-leading) + tlm[5]
                tlm = [tlm[0], tlm[1], tlm[2], tlm[3], new_e, new_f]
                tm = list(tlm)
            elif val in ("Tj", "'", '"'):
                if val in ("'", '"'):
                    new_e = tlm[2] * (-leading) + tlm[4]
                    new_f = tlm[3] * (-leading) + tlm[5]
                    tlm = [tlm[0], tlm[1], tlm[2], tlm[3], new_e, new_f]
                    tm = list(tlm)
                if operands:
                    op_kind, op_val = operands[-1]
                    cmap = font_name_cmaps.get(current_font, {})
                    decoded = ""
                    if op_kind == "hex":
                        decoded = _decode_hex_token(op_val, cmap)
                    elif op_kind == "lit":
                        decoded = _decode_literal_token(op_val, cmap)
                    if decoded.strip():
                        spans.append((tm[4], tm[5], decoded))
            elif val == "TJ":
                if operands and operands[-1][0] == "array":
                    cmap = font_name_cmaps.get(current_font, {})
                    decoded = _decode_tj_array(operands[-1][1], cmap)
                    if decoded.strip():
                        spans.append((tm[4], tm[5], decoded))

            operands.clear()

    return spans


def _build_font_name_cmaps(objs: dict[int, bytes]) -> dict[str, dict[int, str]]:
    font_cmaps: dict[int, dict[int, str]] = {}
    for obj_num, body in objs.items():
        m_tu = re.search(rb"/ToUnicode\s+(\d+)\s+\d+\s+R", body)
        if m_tu:
            tu_num = int(m_tu.group(1))
            if tu_num in objs:
                font_cmaps[obj_num] = _parse_tounicode_cmap(_extract_stream(objs[tu_num]))

    font_name_cmaps: dict[str, dict[int, str]] = {}
    for body in objs.values():
        for m_font in re.finditer(rb"/([A-Za-z0-9_+-]+)\s+(\d+)\s+\d+\s+R", body):
            target = int(m_font.group(2))
            if target in font_cmaps:
                font_name_cmaps[m_font.group(1).decode("latin1")] = font_cmaps[target]
    return font_name_cmaps


def extract_pdf_positioned_spans(pdf_bytes: bytes) -> list[list[tuple[float, float, str]]]:
    """
    標準ライブラリのみで PDF の各ページから座標付きテキストスパン `[(x, y, text), ...]` を抽出する。
    表形式 PDF の列位置判定（空セルの区別）などに利用する。
    """
    objs = _parse_pdf_objects(pdf_bytes)
    if not objs:
        return []

    font_name_cmaps = _build_font_name_cmaps(objs)
    page_groups = _find_page_content_groups(objs)
    pages_spans: list[list[tuple[float, float, str]]] = []

    for group in page_groups:
        combined_chunks: list[bytes] = []
        for num in group:
            body = objs.get(num)
            if not body:
                continue
            sb = _extract_stream(body)
            if sb:
                combined_chunks.append(sb)
        if not combined_chunks:
            continue
        merged = b"\n".join(combined_chunks)
        if b"BT" in merged:
            pages_spans.append(_decode_content_spans(merged, font_name_cmaps))

    return pages_spans


def _spans_to_lines(spans: list[tuple[float, float, str]]) -> list[str]:
    lines: list[str] = []
    prev_y: float | None = None
    prev_x: float | None = None
    for cur_x, cur_y, chunk in spans:
        same_line = (
            lines
            and prev_y is not None
            and abs(cur_y - prev_y) <= 2.5
            and (prev_x is None or cur_x >= prev_x - 2.0)
        )
        if same_line:
            lines[-1] = lines[-1] + chunk
        else:
            lines.append(chunk.strip())
        prev_y = cur_y
        prev_x = cur_x
    return [re.sub(r"[ \t]+", " ", line).strip() for line in lines if line.strip()]


def extract_pdf_text_pure_python(pdf_bytes: bytes) -> str:
    """標準ライブラリのみで PDF の全ページからテキストを抽出する"""
    all_lines: list[str] = []
    for page_spans in extract_pdf_positioned_spans(pdf_bytes):
        all_lines.extend(_spans_to_lines(page_spans))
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
