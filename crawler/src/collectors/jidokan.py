"""
前橋市の児童館（全7館）月別おたより PDF コレクター
https://www.city.maebashi.gunma.jp/soshiki/kodomomiraibu/kodomoshisetsu/gyomu/3/2/3803.html

市営5館（日吉・あさくら・おおども・しもこいで・かすかわ）は地域子育て支援センター事業を併設し、
NPO法人すみれの会運営の2館（ふじみ・ふじみアリス分館）と合わせて全7館が毎月おたより PDF を公開している。
Word/Publisher 由来のテキストボックス順序ズレや座標反転に対応するため、
`extract_pdf_positioned_spans` の 2 次元座標をもとにカラム分割・カード抽出を行う。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from html import unescape
import re
from typing import Optional
import unicodedata
import urllib.parse

from ..facilities import Facility, resolve_facility
from ..models import RawEventRecord, SourceType
from ..pdf_text import extract_pdf_positioned_spans
from .common import (
    _build_related_links,
    _http_get_bytes,
    _http_get_text,
    _scrub_pii,
    _strip_html,
)

JIDOKAN_LIST_PAGE_URL = (
    "https://www.city.maebashi.gunma.jp/soshiki/kodomomiraibu/kodomoshisetsu/gyomu/3/2/3803.html"
)


@dataclass(frozen=True)
class JidokanFacilitySpec:
    facility_id: str
    match_keywords: tuple[str, ...]
    default_venue_name: str
    default_address: str
    website_url: Optional[str] = None


# 注意: 「ふじみじどうかんアリス」は「ふじみじどうかん」を部分文字列に含むため先に配置する
JIDOKAN_FACILITY_SPECS: tuple[JidokanFacilitySpec, ...] = (
    JidokanFacilitySpec(
        facility_id="hiyoshi_jidoukan",
        match_keywords=("日吉児童館",),
        default_venue_name="日吉児童館",
        default_address="前橋市日吉町二丁目17-10（総合福祉会館内）",
    ),
    JidokanFacilitySpec(
        facility_id="asakura_jidoukan",
        match_keywords=("あさくら", "朝倉児童館"),
        default_venue_name="グローバルキッズパーク児童館あさくら",
        default_address="前橋市朝倉町170-3",
    ),
    JidokanFacilitySpec(
        facility_id="ootomo_jidoukan",
        match_keywords=("おおども", "大友児童館"),
        default_venue_name="グローバルキッズパーク児童館おおども",
        default_address="前橋市大友町一丁目8番地",
    ),
    JidokanFacilitySpec(
        facility_id="shimokoide_jidoukan",
        match_keywords=("しもこいで", "下小出児童館"),
        default_venue_name="グローバルキッズパーク児童館しもこいで",
        default_address="前橋市下小出町二丁目15",
    ),
    JidokanFacilitySpec(
        facility_id="kasukawa_jidoukan",
        match_keywords=("かすかわ児童館", "粕川児童館", "げんき館"),
        default_venue_name="かすかわ児童館（げんき館）",
        default_address="前橋市粕川町込皆戸526",
    ),
    JidokanFacilitySpec(
        facility_id="fujimi_alice_jidoukan",
        match_keywords=("ふじみじどうかんアリス", "じどうかんアリス"),
        default_venue_name="ふじみじどうかんアリス（分館）",
        default_address="前橋市富士見町原之郷1758",
        website_url="https://gfjidoukan.jimdofree.com/",
    ),
    JidokanFacilitySpec(
        facility_id="fujimi_jidoukan",
        match_keywords=("ふじみじどうかん", "ふじみ児童館", "富士見児童館"),
        default_venue_name="ふじみじどうかん",
        default_address="前橋市富士見町小暮814",
        website_url="https://gfjidoukan.jimdofree.com/",
    ),
)


@dataclass(frozen=True)
class JidokanNewsletterLink:
    facility: JidokanFacilitySpec
    label_month: int
    pdf_url: str
    label_text: str


@dataclass
class JidokanParsedEvent:
    title: str
    event_date: date
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    target_age: str = ""
    requires_reservation: Optional[bool] = None
    venue_override: Optional[str] = None
    summary: str = ""
    is_next_month_preview: bool = False
    is_childcare_support: bool = False


# 日時アンカー行（「日時: ...」「・日時...」「日程: ...」「1月13日(水)...」）
_ANCHOR_START_RE = re.compile(
    r"^(?:[・･\*＊]?\s*(?:日時|日程)\s*[:：；;\.…・]|"
    r"\d{1,2}\s*月\s*\d{1,2}\s*日\s*[（(][月火水木金土日][)）])"
)

# 翌月予定一覧の1行項目（「2月4日(木)おおきくな~れ!」「9日(火)◎いっしょに遊ぼう」など、
# 曜日の直後に時刻ではなくイベント名が続く行）
_ONE_LINE_PREVIEW_RE = re.compile(
    r"^(?:\d{1,2}\s*月\s*)?\d{1,2}\s*日\s*[（(][月火水木金土日][)）]\s*(?!(?:午前|午後|終日|\d{1,2}\s*[:：]|[~〜\-・･]))\S"
)

# 翌月予定セクション見出し
_NEXT_MONTH_HDR_RE = re.compile(
    r"^(?:[~～]?\s*(\d{1,2})\s*月の(?:予定|行事)|来月の予定|日程\s*行事|申込開始日\s*日程)"
)

# タイトルになり得ないメタデータ・定型文・フッター行
_NON_TITLE_RE = re.compile(
    r"^(?:[・･\*＊【\[◎★☆]?\s*(?:日時|日程|時間|対象|講師|定員|持ち物|受付|申込|場所|参加費|材料費|開館|休館|実施日時|TEL|FAX|〒|ホームアドレス)|"
    r"[※\*＊⚠✿]|"
    r"自由参加|どなたでも|当日自由参加|当日受付|またはお電話で|お電話で|"
    r"[☆◎★]*\s*(?:地域)?子育て支援センター事業|"
    r"児童館利用者?アンケート|皆さんの声|こちらの(?:二次元|QR)|前橋市(?:子ども|こども)|"
    r"MAEBASHI\s*_?\s*KODOMO|"
    r"=*お知らせ=*|★お知らせ★|あけまして|今年も|皆様良いお年|"
    r"令和\d+年|20\d{2}年|"
    r"ふじみじどうかん|アリスだより|じどうかんアリス|"
    r"前橋市.+町|下小出町|027-|☎|TEL)"
)

# フッターや別セクションの開始行（カード本文の打ち切り条件）
_CARD_STOP_RE = re.compile(
    r"^(?:児童館利用者?アンケート|開館日|開館時間|前橋市.+町|下小出町|〒|"
    r"令和\d+年|20\d{2}年|ふじみじどうかん|じどうかんアリス|"
    r"=*お知らせ=*|★お知らせ★|あけまして|今年も|皆様良いお年|"
    r"前橋市(?:子ども|こども)|✿|MAEBASHI\s*_?\s*KODOMO|"
    r"☆?イベント等|☆?子育て支援センター事業|★?地域?子育て支援センター)"
)

# 講師（個人名）行の検出（PII 除去用）
_INSTRUCTOR_LINE_RE = re.compile(r"^[☆◎★【\[]*\s*講師\s*[】\]]*\s*[:：；;\.…・]?")
# 電話番号・FAX・URL・QR 誘導など不要ノイズ行
_NOISE_BODY_RE = re.compile(
    r"(?:こちらの(?:二次元|QR)コード|アンケート|インスタグラム|Instagram|MAEBASHI\s*_?\s*KODOMO|見本です[→⇒]|0\d{1,3}[-ー－(（]\d{2,4}[-ー－)）]\d{3,4}|TEL|FAX)"
)
# 敬称付き個人名を含む断片（「峰岸圭衣さん」「門田麻衣先生」等）
_PERSONAL_NAME_FRAG_RE = re.compile(
    r"[\u4e00-\u9fff\u3040-\u309f]{1,5}\s*[\u4e00-\u9fff\u3040-\u309f]{1,5}\s*(?:先生|さん)"
)
_COMMON_NON_PERSON_SAN_WORDS: tuple[str, ...] = (
    "お店屋さん",
    "パパさん",
    "ママさん",
    "お子さん",
    "お母さん",
    "お父さん",
    "サンタさん",
    "幼児さん",
    "皆さん",
    "みなさん",
    "お兄さん",
    "お姉さん",
    "たこさん",
)


def _norm_text(s: str) -> str:
    s = unicodedata.normalize("NFKC", s)
    s = (
        s.replace("～", "~")
        .replace("〜", "~")
        .replace("−", "-")
        .replace("―", "-")
        .replace("—", "-")
    )
    return s.strip()


def _est_width(text: str) -> float:
    return sum(5.0 if ord(ch) < 128 else 9.0 for ch in text)


def _infer_year_for_month(target_month: int, reference_date: date) -> int:
    """基準日から最も近い年を推定する（例: 12月基準で1月→翌年、1月基準で12月→前年）"""
    candidates = [reference_date.year - 1, reference_date.year, reference_date.year + 1]
    best_year = reference_date.year
    best_dist = 9999
    for yr in candidates:
        d = date(yr, target_month, 15)
        dist = abs((d - reference_date).days)
        if dist < best_dist:
            best_dist = dist
            best_year = yr
    return best_year


def _detect_newsletter_year(all_text: str, label_month: int, reference_date: date) -> int:
    """PDF 本文から年（西暦 / 令和）を検出する。見つからなければ基準日から推定する。"""
    norm = _norm_text(all_text)
    # 2026年12月 / 2027年1月
    for m in re.finditer(r"(20\d{2})\s*年\s*(\d{1,2})\s*月", norm):
        yr, mo = int(m.group(1)), int(m.group(2))
        if mo == label_month and 2020 <= yr <= 2035:
            return yr
    # 令和8年12月 / 令和9年1月
    for m in re.finditer(r"令和\s*(\d{1,2})\s*年\s*(\d{1,2})\s*月", norm):
        yr = 2018 + int(m.group(1))
        mo = int(m.group(2))
        if mo == label_month and 2020 <= yr <= 2035:
            return yr
    return _infer_year_for_month(label_month, reference_date)


def _match_jidokan_facility(row_text: str) -> Optional[JidokanFacilitySpec]:
    norm = _norm_text(row_text)
    for spec in JIDOKAN_FACILITY_SPECS:
        if any(kw in norm for kw in spec.match_keywords):
            return spec
    return None


def find_jidokan_newsletter_pdfs(
    html: str,
    base_url: str = JIDOKAN_LIST_PAGE_URL,
) -> list[JidokanNewsletterLink]:
    """前橋市児童館一覧ページ HTML から各児童館の「〇月のおたより」PDF リンクを抽出する"""
    results: list[JidokanNewsletterLink] = []
    seen_urls: set[str] = set()

    for tr_html in re.findall(r"<tr\b[^>]*>(.*?)</tr>", html, re.S | re.I):
        row_plain = _strip_html(tr_html)
        spec = _match_jidokan_facility(row_plain)
        if spec is None:
            continue

        for href, raw_label in re.findall(
            r'<a[^>]+href=["\']([^"\']+\.pdf[^"\']*)["\'][^>]*>(.*?)</a>',
            tr_html,
            re.S | re.I,
        ):
            label = _norm_text(_strip_html(raw_label))
            m_mo = re.search(r"(\d{1,2})\s*月のおたお?より", label)
            if not m_mo:
                continue
            month_num = int(m_mo.group(1))
            if not (1 <= month_num <= 12):
                continue
            abs_url = urllib.parse.urljoin(base_url, unescape(href).strip())
            if abs_url in seen_urls:
                continue
            seen_urls.add(abs_url)
            results.append(
                JidokanNewsletterLink(
                    facility=spec,
                    label_month=month_num,
                    pdf_url=abs_url,
                    label_text=label,
                )
            )
    return results


def _normalize_spans(
    raw_spans: list[tuple[float, float, str]],
) -> list[tuple[float, float, str]]:
    """DPI/用紙サイズ差と上下反転座標（トップダウン CTM）を A4 上向き座標系へ正規化する"""
    spans = [(x, y, _norm_text(t)) for x, y, t in raw_spans if t.strip()]
    if not spans:
        return []

    max_x = max(s[0] for s in spans)
    scale = (max_x / 550.0) if max_x > 610.0 else 1.0
    spans = [(x / scale, y / scale, t) for x, y, t in spans]

    # 曜日ヘッダ行を検出して Y 軸向きを判定
    y_rows: list[list] = []
    for x, y, t in spans:
        for r in y_rows:
            if abs(r[0] - y) <= 4.5:
                r[1].append((x, t))
                break
        else:
            y_rows.append([y, [(x, t)]])

    cal_y: Optional[float] = None
    for y, items in y_rows:
        joined = re.sub(r"\s+", "", "".join(t for _, t in sorted(items)))
        if "月火水木金土" in joined:
            cal_y = y
            break

    if cal_y is not None:
        above = sum(1 for _, y, _ in spans if y > cal_y + 20.0)
        below = sum(1 for _, y, _ in spans if y < cal_y - 20.0)
        if above > below:
            max_ys = max(y for _, y, _ in spans)
            spans = [(x, max_ys - y + 40.0, t) for x, y, t in spans]

    return spans


def _find_calendar_bot_y(spans: list[tuple[float, float, str]]) -> Optional[float]:
    """カレンダーグリッド（月火水木金土〜末日週）の下端 Y 座標を返す。カレンダーが無い場合は None。"""
    y_rows: list[list] = []
    for x, y, t in spans:
        for r in y_rows:
            if abs(r[0] - y) <= 3.5:
                r[1].append((x, t))
                break
        else:
            y_rows.append([y, [(x, t)]])
    y_rows.sort(key=lambda r: r[0], reverse=True)

    cal_top_y: Optional[float] = None
    for y, items in y_rows:
        joined = re.sub(r"\s+", "", "".join(t for _, t in sorted(items)))
        if "月火水木金土" in joined:
            cal_top_y = y
            break
    if cal_top_y is None:
        return None

    last_week_y = cal_top_y
    prev_max = 0
    for y, items in y_rows:
        if y >= cal_top_y - 4.0:
            continue
        if cal_top_y - y > 320.0:
            break
        items_sorted = sorted(items, key=lambda it: it[0])
        merged: list[tuple[float, str]] = []
        for x, t in items_sorted:
            if merged and x - (merged[-1][0] + _est_width(merged[-1][1])) <= 8.0:
                merged[-1] = (merged[-1][0], merged[-1][1] + t)
            else:
                merged.append((x, t))

        nums: list[int] = []
        for _, t in merged:
            m = re.match(
                r"^(\d{1,2})(?:/(\d{1,2}))?(?:$|休館日|受付|申込|成人の日|お正月|伝承|おおきく|自由)",
                t,
            )
            if m:
                d1 = int(m.group(1))
                if 1 <= d1 <= 31:
                    nums.append(d1)
                if m.group(2) and 1 <= int(m.group(2)) <= 31:
                    nums.append(int(m.group(2)))

        if len(nums) >= 2 and max(nums) >= prev_max and (last_week_y - y) <= 85.0:
            last_week_y = y
            prev_max = max(nums)
        elif prev_max >= 24 and any(n in (28, 29, 30, 31) for n in nums) and (last_week_y - y) <= 65.0:
            last_week_y = y
            prev_max = max(prev_max, max(nums))

    return last_week_y - 25.0


def _merge_horizontal_segments(
    spans: list[tuple[float, float, str]],
    y_tol: float = 2.5,
) -> list[tuple[float, float, float, str]]:
    """
    同一ベースライン (y_tol=2.5pt) 上の近接スパンを横方向に結合して
    単語・日付の塊 (x0, x1, y, text) を作る（別カラムや別行の迷子文字と混ざらない）。
    """
    rows: list[list] = []
    for x, y, t in spans:
        for r in rows:
            if abs(r[0] - y) <= y_tol:
                r[1].append((x, t))
                break
        else:
            rows.append([y, [(x, t)]])
    rows.sort(key=lambda r: r[0], reverse=True)

    segments: list[tuple[float, float, float, str]] = []
    for y, items in rows:
        items.sort(key=lambda it: it[0])
        row_segs: list[list] = []
        for x, t in items:
            w = _est_width(t)
            if row_segs:
                px0, px1, pt = row_segs[-1]
                # 新しいカラム先頭の定型トークン（対象:/日時:/★/<持ち物>等）が離れた位置から始まる場合は強制分割
                starts_new_block = (
                    (x - px0) >= 110.0
                    and bool(
                        re.match(
                            r"^(?:[★☆]|対象\s*[:：；]|日時\s*[:：；]|日程\s*[:：；]|申込\s*[:：；]|受付\s*[:：；]|定員\s*[:：；]|[<＜]持ち物[>＞])",
                            t,
                        )
                    )
                )
                # 日付・時刻トークン内のやや広めの文字間を許容しつつ、カラム間ギャップは確実に分割する
                max_gap = 22.0 if (
                    len(pt) <= 14 and re.search(r"[\d月日:：~()（）・･…\.]$", pt)
                ) else 14.0
                if not starts_new_block and (x - px1) <= max_gap:
                    sep = ""
                    # 「1月2」「6日」のような2桁日や「16:0」「0」ではスペースを入れず、複数日程「1/18」「1/25」のみスペースを入れる
                    if (
                        pt
                        and t
                        and pt[-1].isdigit()
                        and t[0].isdigit()
                        and (x - px1) > 4.0
                        and not re.search(r"月\d$", pt)
                        and not re.search(r":\d$", pt)
                        and not re.match(r"^\d日", t)
                    ):
                        sep = " "
                    row_segs[-1][2] = pt + sep + t
                    row_segs[-1][1] = max(px1, x + w)
                    continue
            row_segs.append([x, x + w, t])
        for x0, x1, txt in row_segs:
            if txt.strip():
                segments.append((x0, x1, y, txt.strip()))
    return segments


def _detect_column_starts(segments: list[tuple[float, float, float, str]]) -> list[float]:
    """詳細カードの日時アンカー左端 X 座標からカラム開始位置を自動検出する"""
    anchor_xs: list[float] = []
    for x0, x1, y, txt in segments:
        if _ANCHOR_START_RE.search(txt) and not _ONE_LINE_PREVIEW_RE.match(txt):
            anchor_xs.append(x0)

    if not anchor_xs:
        return [0.0]

    anchor_xs.sort()
    clusters: list[list[float]] = []
    for x in anchor_xs:
        if clusters and x - clusters[-1][0] <= 48.0:
            clusters[-1].append(x)
        else:
            clusters.append([x])
    return [min(c) for c in clusters]


def _assign_segment_to_column(seg_x0: float, col_starts: list[float]) -> int:
    """
    横結合済みセグメントの左端 X を最も自然なカラムへ割り当てる。
    2カラム間で余裕がある場合（例: しもこいで 51.6 vs 318.6）はカラム左端より最大 48pt 左の
    見出し・表開始位置も正しく右カラムへ収める。
    """
    best_idx = 0
    for idx in range(1, len(col_starts)):
        prev_cx = col_starts[idx - 1]
        cx = col_starts[idx]
        boundary = max(prev_cx + 90.0, cx - 48.0)
        if seg_x0 >= boundary:
            best_idx = idx
    return best_idx


def _clean_title_line(text: str) -> str:
    cleaned = re.sub(r"^[・･◎★☆【\[\s]+|[・･◎★☆】\]\s]+$", "", text).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    # 末尾に全角・半角の不要装飾が残っていれば除去
    cleaned = re.sub(r"[・･]{2,}", "", cleaned).strip()
    return cleaned


def _parse_times_from_text(text: str) -> tuple[Optional[str], Optional[str], str]:
    """
    日時文字列から (start_time, end_time, time_note) を抽出する。
    PDF フォント欠損で「10:3011:30」「10:30 11:30」「16:0 0~16:45」になっても復元する。
    """
    # 「16:0 0」のように時分内部に紛れたスペースを除去
    compact = re.sub(r"(\d)\s*:\s*(\d)\s+(\d)", r"\1:\2\3", text)
    compact = re.sub(r"(\d{1,2})\s*:\s*(\d{2})", r"\1:\2", compact)

    # 1. 明示レンジ（10:30~11:30 / 10:30 11:30 / 10:3011:30）
    m_rng = re.search(r"(\d{1,2}):(\d{2})\s*[~〜\-ー]?\s*(\d{1,2}):(\d{2})", compact)
    if m_rng:
        h1, m1, h2, m2 = int(m_rng.group(1)), int(m_rng.group(2)), int(m_rng.group(3)), int(m_rng.group(4))
        if 0 <= h1 <= 23 and 0 <= m1 <= 59 and 0 <= h2 <= 23 and 0 <= m2 <= 59:
            return f"{h1:02d}:{m1:02d}", f"{h2:02d}:{m2:02d}", ""

    # 2. 開始時刻のみ（10:30~ / 10:30）
    m_st = re.search(r"(\d{1,2}):(\d{2})", compact)
    if m_st:
        h1, m1 = int(m_st.group(1)), int(m_st.group(2))
        if 0 <= h1 <= 23 and 0 <= m1 <= 59:
            return f"{h1:02d}:{m1:02d}", None, ""

    # 3. 終日・午前中などの定性表記
    if "終日" in compact:
        return None, None, "終日"
    if "午前中" in compact:
        return None, None, "午前中"
    return None, None, ""


def _resolve_date_safe(year: int, month: int, day: int) -> Optional[date]:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _resolve_year_relative_to_newsletter(month: int, base_year: int, base_month: int) -> int:
    if base_month >= 10 and month <= 3:
        return base_year + 1
    if base_month <= 3 and month >= 10:
        return base_year - 1
    return base_year


def _parse_dates_from_anchor_lines(
    anchor_text: str,
    base_year: int,
    base_month: int,
) -> list[date]:
    """
    詳細カードの「日時：...」「日程：...」行（複数行結合済み）から開催日リストを抽出する。
    対応パターン:
    - 未定 -> []
    - 日程: 1/18 1/25 2/1 2/8 2/15 -> スラッシュ区切り複数日
    - 1月4日(月)~7日(木) / 1月4日(月) 9日(土)終日 -> 連続期間（休館日である日曜を除外するかは最大7日以内を展開）
    - 12月1日(火)・2日(水) / 1月4日(月)・5日(火)・6日(水) -> 列挙複数日
    - ・日時...・5日・19日(火) -> 月省略の複数日
    - 1月13日(水)10:30~11:30 / 15日(金)10:30~11:00 -> 単一日
    """
    if "未定" in anchor_text:
        return []

    # 「受付:」「申込:」が誤って混入していたら手前で切る
    text = re.split(r"(?:受付|申込)\s*[:：；;\.]", anchor_text)[0]
    dates: list[date] = []

    # Pattern A: スラッシュ複数日（例: 日程:1/18 1/25 2/1 2/8 2/15 (計5回月曜日)）
    slash_hits = re.findall(r"(\d{1,2})\s*/\s*(\d{1,2})", text)
    if slash_hits and not re.search(r"\d\s*月", text):
        for m_s, d_s in slash_hits:
            mo, dy = int(m_s), int(d_s)
            if 1 <= mo <= 12 and 1 <= dy <= 31:
                yr = _resolve_year_relative_to_newsletter(mo, base_year, base_month)
                dt = _resolve_date_safe(yr, mo, dy)
                if dt and dt not in dates:
                    dates.append(dt)
        return dates

    # Pattern B: 日付レンジ（1月4日(月)~7日(木) または 1月4日(月) 9日(土)終日 のような波ダッシュ欠損レンジ）
    m_range = re.search(
        r"(?:(\d{1,2})\s*月\s*)?(\d{1,2})\s*日\s*(?:\([月火水木金土日]\))?\s*(?:[~〜\-ー]|(?:\s+(?=(\d{1,2})\s*日\s*\([月火水木金土日]\)\s*終日)))\s*(?:(\d{1,2})\s*月\s*)?(\d{1,2})\s*日",
        text,
    )
    if m_range:
        m1 = int(m_range.group(1)) if m_range.group(1) else base_month
        d1 = int(m_range.group(2))
        m2 = int(m_range.group(4)) if m_range.group(4) else m1
        d2 = int(m_range.group(5))
        y1 = _resolve_year_relative_to_newsletter(m1, base_year, base_month)
        y2 = _resolve_year_relative_to_newsletter(m2, base_year, base_month)
        start_d = _resolve_date_safe(y1, m1, d1)
        end_d = _resolve_date_safe(y2, m2, d2)
        if start_d and end_d and 0 <= (end_d - start_d).days <= 10:
            # 2日連続（例: 19日・20日）ならそのまま、3日以上のレンジなら日曜（児童館休館日）をスキップ
            span_days = (end_d - start_d).days
            cur = start_d
            while cur <= end_d:
                if span_days >= 2 and cur.weekday() == 6:  # Sunday
                    cur += timedelta(days=1)
                    continue
                dates.append(cur)
                cur += timedelta(days=1)
            return dates

    # Pattern C: 単一日または列挙複数日（「12月1日(火)・2日(水)」「・5日・19日(火)」「1月19日(火)20日(水)」）
    # まず最初に出現する月を保持し、後続の「X日」にも引き継ぐ
    cur_month = base_month
    for m_tok in re.finditer(r"(?:(\d{1,2})\s*月\s*)?(\d{1,2})\s*日", text):
        if m_tok.group(1):
            cur_month = int(m_tok.group(1))
        dy = int(m_tok.group(2))
        if 1 <= cur_month <= 12 and 1 <= dy <= 31:
            yr = _resolve_year_relative_to_newsletter(cur_month, base_year, base_month)
            dt = _resolve_date_safe(yr, cur_month, dy)
            if dt and dt not in dates:
                dates.append(dt)

    return dates


def _clean_target_age(raw: str) -> str:
    """対象年齢テキストから定員ノイズ等を除き、欠損した波ダッシュを補完する"""
    s = _norm_text(raw)
    # 同一行に混ざる「・定員...」「・参加費...」「※要予約」以降をカット
    s = re.split(r"(?:[・･]\s*(?:定員|参加費|申込|受付)|※\s*(?:要予約|予約不要|幼児保護者|保護者))", s)[0]
    # 末尾に付いた「10組」「12名」「15組」などの定員表記を除去
    s = re.sub(r"\s*\d+\s*(?:組|名|人)(?:\([^)]*\))?\s*$", "", s)
    # PDF フォント欠損で「首が据わった子はいはい」「首が据わった子はいはい前」になった場合の補完
    s = re.sub(r"(首(?:が|の)(?:すわ|据わ|座)った子)\s*(はいはい|ハイハイ)", r"\1〜\2", s)
    return s.strip(" ・･:：；;")


def _contains_personal_name_fragment(text: str) -> bool:
    """一般的な呼称（「パパさん」「お店屋さん」等）を除き、敬称付き個人名断片を含むか判定する"""
    masked = text
    for safe_word in _COMMON_NON_PERSON_SAN_WORDS:
        masked = masked.replace(safe_word, "")
    return bool(_PERSONAL_NAME_FRAG_RE.search(masked))


def _scrub_jidokan_text(text: str, scrub_person_fragments: bool = True) -> str:
    """児童館 PDF 由来の本文から個人名（講師名等）・電話番号等の PII を確実に除去する"""
    s = _scrub_pii(text)
    if scrub_person_fragments:
        def _repl(match: re.Match[str]) -> str:
            tok = match.group(0)
            if any(safe_word in tok for safe_word in _COMMON_NON_PERSON_SAN_WORDS):
                return tok
            return ""

        s = _PERSONAL_NAME_FRAG_RE.sub(_repl, s)
    s = re.sub(r"\s{2,}", " ", s).strip()
    return s


def _parse_detail_card(
    title: str,
    body_lines: list[str],
    base_year: int,
    base_month: int,
    is_childcare_support: bool = False,
) -> list[JidokanParsedEvent]:
    """1枚の詳細イベントカードを 1件以上の JidokanParsedEvent へ構造化する"""
    if not title or title == "(TITLE_MISSING)":
        return []

    # 日時・日程・時刻行を集約（日時行の直後に時刻・続きの日付が来るパターンに対応）
    date_lines = [body_lines[0]]
    consumed: set[int] = {0}
    for idx in range(1, min(len(body_lines), 4)):
        ln = body_lines[idx]
        if re.match(
            r"^(?:時間\s*[:：；;]|(?:\d{1,2}\s*/\s*\d{1,2})|(?:\d{1,2}\s*日\s*\([月火水木金土日]\))|"
            r"(?:\d{1,2}\s*:\s*\d{1,2})|(?:終日|午前中)|(?:\(計\d+回))",
            ln,
        ):
            date_lines.append(ln)
            consumed.add(idx)
        else:
            break

    date_chunk = " ".join(date_lines)
    event_dates = _parse_dates_from_anchor_lines(date_chunk, base_year, base_month)
    if not event_dates:
        return []

    start_time, end_time, time_note = _parse_times_from_text(date_chunk)

    target_age = ""
    capacity = ""
    fee = ""
    belongings = ""
    reservation_note = ""
    venue_override: Optional[str] = None
    requires_reservation: Optional[bool] = None
    desc_lines: list[str] = []

    # 終日自由参加などのフラグを date_chunk からも確認
    if any(k in date_chunk for k in ("自由参加", "予約不要", "当日自由参加")):
        requires_reservation = False

    i = 1
    while i < len(body_lines):
        if i in consumed:
            i += 1
            continue
        ln = body_lines[i]
        i += 1

        # 講師行（個人名）は完全にスキップ（PII 防止）
        if _INSTRUCTOR_LINE_RE.match(ln):
            continue
        # 電話番号・QR・アンケート等のノイズ行はスキップ
        if _NOISE_BODY_RE.search(ln):
            continue

        # 対象
        m_tgt = re.match(r"^[・･【\[]?\s*対象\s*[】\]]?\s*[:：；;\.…・]*\s*(.+)", ln)
        if m_tgt:
            tgt_val = m_tgt.group(1)
            # 同一行に定員・参加費・予約不要が併記されている場合はそれぞれ拾う
            m_cap_in = re.search(r"定員\s*[:：；;\.…・]+\s*([^・※\n]+)", tgt_val)
            if m_cap_in and not capacity:
                capacity = m_cap_in.group(1).strip()
            m_fee_in = re.search(r"参加費\s*[:：；;\.…・]+\s*([^・※\n]+)", tgt_val)
            if m_fee_in and not fee:
                fee = m_fee_in.group(1).strip()
            if "予約不要" in tgt_val or "自由参加" in tgt_val:
                requires_reservation = False
            elif "要予約" in tgt_val:
                requires_reservation = True

            # 次行が対象の折り返し続き（例: 「はいはい(妊婦不可)」「3年生」）なら結合
            if i < len(body_lines) and not re.match(
                r"^[・･【\[※\*＊★☆]?(?:対象|講師|定員|持ち物|受付|申込|場所|参加費|材料費)",
                body_lines[i],
            ):
                nxt = body_lines[i]
                if (
                    len(nxt) <= 14
                    and not _INSTRUCTOR_LINE_RE.match(nxt)
                    and not _contains_personal_name_fragment(nxt)
                    and re.search(r"(?:はいはい|ハイハイ|年生|組|名|幼児|保護者|まで|未満|以上)", nxt)
                    and not any(k in nxt for k in ("当日受付", "先着", "予約"))
                ):
                    tgt_val = f"{tgt_val} {nxt}"
                    i += 1
            target_age = _clean_target_age(tgt_val)
            continue

        # 定員
        m_cap = re.match(r"^[・･【\[]?\s*定員\s*[】\]]?\s*[:：；;\.…・]*\s*(.+)", ln)
        if m_cap:
            cap_val = m_cap.group(1).strip()
            m_fee_in = re.search(r"参加費\s*[:：；;\.…・]+\s*([^・※\n]+)", cap_val)
            if m_fee_in and not fee:
                fee = m_fee_in.group(1).strip()
                cap_val = re.split(r"[・･]\s*参加費", cap_val)[0].strip()
            capacity = cap_val
            continue

        # 参加費・材料費
        m_fee = re.match(r"^[・･【\[]?\s*(?:参加費|材料費)\s*[】\]]?\s*[:：；;\.…・]*\s*(.+)", ln)
        if m_fee:
            fee_val = m_fee.group(1).strip()
            if "要予約" in fee_val:
                requires_reservation = True
            elif "予約不要" in fee_val:
                requires_reservation = False
            fee = re.sub(r"※\s*(?:要予約|予約不要).*", "", fee_val).strip()
            continue

        # 持ち物
        m_bel = re.match(r"^[・･【\[<＜]?\s*持ち物\s*[】\]>＞]?\s*[:：；;\.…・]*\s*(.+)", ln)
        if m_bel:
            belongings = m_bel.group(1).strip()
            continue

        # 場所（公民館など館外会場の上書き）
        m_pl = re.match(r"^[・･【\[]?\s*場所\s*[】\]]?\s*[:：；;\.…・]*\s*(.+)", ln)
        if m_pl:
            venue_override = m_pl.group(1).strip()
            continue

        # 受付・申込
        m_res = re.match(r"^[・･【\[]?\s*(?:受付|申込)\s*[】\]]?\s*[:：；;\.…・]*\s*(.+)", ln)
        if m_res:
            res_val = m_res.group(1).strip()
            reservation_note = res_val
            if any(k in res_val for k in ("当日", "自由参加", "不要")):
                requires_reservation = False
            else:
                requires_reservation = True
            continue

        # 予約・自由参加フラグ行
        if any(k in ln for k in ("予約不要", "当日自由参加", "自由参加", "当日受付")):
            if requires_reservation is None:
                requires_reservation = False
            desc_lines.append(ln)
            continue
        if "要予約" in ln:
            requires_reservation = True
            if ln.strip() not in ("※要予約", "要予約"):
                desc_lines.append(ln)
            continue

        # 個人名断片（「佳代子さん」「文子先生」など折り返し残り）を除外
        if _contains_personal_name_fragment(ln):
            continue

        desc_lines.append(ln)

    # サマリー整形
    summary_parts: list[str] = []
    if desc_lines:
        clean_desc = _scrub_jidokan_text(" ".join(desc_lines))
        if clean_desc:
            summary_parts.append(clean_desc)
    meta_parts: list[str] = []
    if time_note:
        meta_parts.append(f"時間目安: {time_note}")
    if capacity:
        meta_parts.append(f"定員: {_scrub_jidokan_text(capacity)}")
    if fee:
        meta_parts.append(f"参加費: {_scrub_jidokan_text(fee)}")
    if belongings:
        meta_parts.append(f"持ち物: {_scrub_jidokan_text(belongings)}")
    if reservation_note:
        meta_parts.append(f"申込・受付: {_scrub_jidokan_text(reservation_note)}")
    if meta_parts:
        summary_parts.append("\n".join(meta_parts))
    summary = "\n\n".join(p for p in summary_parts if p).strip()

    clean_title = _scrub_jidokan_text(title, scrub_person_fragments=False)
    if not clean_title:
        return []

    return [
        JidokanParsedEvent(
            title=clean_title,
            event_date=dt,
            start_time=start_time,
            end_time=end_time,
            target_age=target_age,
            requires_reservation=requires_reservation,
            venue_override=venue_override,
            summary=summary,
            is_next_month_preview=False,
            is_childcare_support=is_childcare_support,
        )
        for dt in event_dates
    ]


def _parse_next_month_preview_lines(
    preview_lines: list[str],
    preview_month: int,
    base_year: int,
    base_month: int,
) -> list[JidokanParsedEvent]:
    """翌月予定ボックス（「~2月の予定~」「2月の行事予定」「来月の予定」等）からイベントを抽出する"""
    events: list[JidokanParsedEvent] = []
    preview_year = _resolve_year_relative_to_newsletter(preview_month, base_year, base_month)

    pending_dates: list[date] = []
    for raw_ln in preview_lines:
        ln = raw_ln.strip()
        if not ln or _NEXT_MONTH_HDR_RE.match(ln):
            continue
        if re.match(r"^(?:日程|日にち)\s*(?:行事|イベント)", ln):
            continue
        if _CARD_STOP_RE.match(ln) or _NOISE_BODY_RE.search(ln):
            break

        # 2列の翌月予定表で左列の申込開始日（例: 「12/26(土)」「1/18(月)」）が先頭に付いていれば剥がす
        ln_clean = re.sub(r"^\d{1,2}/\d{1,2}\([月火水木金土日]\)\s*", "", ln)

        # 1行に「(M月)?D日(曜) タイトル ...」が入っているケース
        m_row = re.match(
            r"^(?:(\d{1,2})\s*月\s*)?(\d{1,2})\s*日?\s*[（(][月火水木金土日][)）](?:\s*[~〜\-・･]\s*(\d{1,2})\s*日?\s*[（(][月火水木金土日][)）])?\s*(.*)$",
            ln_clean,
        )
        if m_row:
            mo = int(m_row.group(1)) if m_row.group(1) else preview_month
            d1 = int(m_row.group(2))
            yr = _resolve_year_relative_to_newsletter(mo, base_year, base_month)
            dt1 = _resolve_date_safe(yr, mo, d1)
            row_dates = [dt1] if dt1 else []
            if m_row.group(3) and dt1:
                d2 = int(m_row.group(3))
                dt2 = _resolve_date_safe(yr, mo, d2)
                if dt2 and 0 < (dt2 - dt1).days <= 7:
                    cur = dt1 + timedelta(days=1)
                    while cur <= dt2:
                        if cur.weekday() != 6:
                            row_dates.append(cur)
                        cur += timedelta(days=1)

            rest = m_row.group(4).strip()
            if not rest:
                # 直前イベントの連続翌日（例: 「9日(火) 手形スタンプ」の直後に「10日(水)」、
                # 「2月26日(金) ひなまつり制作」の直後に「27日(土)」）なら直前イベントの2日目として複製する
                if (
                    not pending_dates
                    and events
                    and len(row_dates) == 1
                    and row_dates[0] == events[-1].event_date + timedelta(days=1)
                ):
                    prev_ev = events[-1]
                    events.append(
                        JidokanParsedEvent(
                            title=prev_ev.title,
                            event_date=row_dates[0],
                            start_time=prev_ev.start_time,
                            end_time=prev_ev.end_time,
                            target_age=prev_ev.target_age,
                            requires_reservation=prev_ev.requires_reservation,
                            summary=prev_ev.summary,
                            is_next_month_preview=True,
                            is_childcare_support=prev_ev.is_childcare_support,
                        )
                    )
                else:
                    pending_dates.extend(row_dates)
                continue

            # 末尾の受付開始日（例: 1/22(金) / 当日 / 自由参加）を分離
            req_res: Optional[bool] = None
            res_note = ""
            m_tail_res = re.search(r"(?:\s*(\d{1,2}/\d{1,2}\([月火水木金土日]\)~?|当日|自由参加))\s*$", rest)
            if m_tail_res:
                res_tok = m_tail_res.group(1).strip()
                rest = rest[: m_tail_res.start()].strip()
                if res_tok in ("当日", "自由参加"):
                    req_res = False
                else:
                    req_res = True
                    res_note = f"受付開始: {res_tok}"

            # 末尾の括弧内対象年齢（例: 「(首が据わった0歳)」「(年中・年長親子)」）を分離
            target_age = ""
            m_age_paren = re.search(r"[（(]([^（）()]{2,20})[）)]\s*$", rest)
            if m_age_paren and re.search(
                r"(?:歳|か月|ヶ月|未就園|未就学|年少|年中|年長|小学|親子|乳児|幼児|首|ハイハイ)",
                m_age_paren.group(1),
            ):
                target_age = m_age_paren.group(1).strip()
                rest = rest[: m_age_paren.start()].strip()

            is_support = "◎" in rest
            title = _clean_title_line(rest)
            all_dts = pending_dates + row_dates
            pending_dates = []
            if title and all_dts:
                summary_lines = ["翌月の開催予定です。時間や詳細は翌月号のおたよりをご確認ください。"]
                if res_note:
                    summary_lines.insert(0, res_note)
                for dt in all_dts:
                    events.append(
                        JidokanParsedEvent(
                            title=_scrub_jidokan_text(title, scrub_person_fragments=False),
                            event_date=dt,
                            start_time=None,
                            end_time=None,
                            target_age=target_age,
                            requires_reservation=req_res,
                            summary="\n".join(summary_lines),
                            is_next_month_preview=True,
                            is_childcare_support=is_support,
                        )
                    )
        elif pending_dates:
            # 直前の日付のみ行に対するタイトル行（例: 「ひなまつり制作」「手形スタンプ」）
            rest = re.sub(r"\s*(?:当日|自由参加|\d{1,2}/\d{1,2}\([月火水木金土日]\)~?)\s*$", "", ln).strip()
            title = _clean_title_line(rest)
            if title and not _NON_TITLE_RE.match(title):
                for dt in pending_dates:
                    events.append(
                        JidokanParsedEvent(
                            title=_scrub_jidokan_text(title, scrub_person_fragments=False),
                            event_date=dt,
                            summary="翌月の開催予定です。時間や詳細は翌月号のおたよりをご確認ください。",
                            is_next_month_preview=True,
                        )
                    )
            pending_dates = []
        elif events and ln.startswith(("(", "（")) and ln.endswith((")", "）")) and len(ln) <= 14:
            # 直前イベントの補足サブタイトル折り返し（例: 「(冬の誕生会)」）
            events[-1].title = f"{events[-1].title}{ln}"

    return events


def parse_jidokan_pdf_events(
    pdf_bytes: bytes,
    facility: JidokanFacilitySpec,
    label_month: int,
    reference_date: date,
) -> tuple[list[JidokanParsedEvent], list[JidokanParsedEvent]]:
    """
    児童館おたより PDF（1ページ）を 2次元座標ベースで解析し、
    (当月詳細イベント一覧, 翌月予定プレビューイベント一覧) のタプルを返す。
    """
    pages = extract_pdf_positioned_spans(pdf_bytes)
    if not pages or not pages[0]:
        return [], []

    raw_spans = pages[0]
    all_raw_text = " ".join(t for _, _, t in raw_spans)
    base_year = _detect_newsletter_year(all_raw_text, label_month, reference_date)

    spans = _normalize_spans(raw_spans)
    cal_bot = _find_calendar_bot_y(spans)
    card_spans = [s for s in spans if (cal_bot is None or s[1] < cal_bot)]

    # 同一ベースライン (2.5pt) で横結合してからカラムへ割り当てることで、
    # 単語の途中分断や迷子括弧による行破壊を防ぐ
    segments = _merge_horizontal_segments(card_spans, y_tol=2.5)
    col_starts = _detect_column_starts(segments)

    col_buckets: list[list[tuple[float, float, float, str]]] = [[] for _ in col_starts]
    for seg in segments:
        c_idx = _assign_segment_to_column(seg[0], col_starts)
        col_buckets[c_idx].append(seg)

    detail_events: list[JidokanParsedEvent] = []
    preview_events: list[JidokanParsedEvent] = []

    for bucket in col_buckets:
        if not bucket:
            continue
        # カラム内を上から下へ並べる
        bucket.sort(key=lambda s: (-round(s[2] / 3.0), s[0]))

        # 同一カラム内で Y が近接 (<3.0pt) している断片のみ結合
        lines: list[tuple[float, str]] = []
        for x0, x1, y, txt in bucket:
            if lines and abs(lines[-1][0] - y) <= 3.0:
                prev_txt = lines[-1][1]
                sep = " " if (prev_txt and txt and prev_txt[-1].isascii() and txt[0].isascii()) else ""
                lines[-1] = (lines[-1][0], f"{prev_txt}{sep}{txt}")
            else:
                lines.append((y, txt))

        # まず翌月予定セクションを分離する
        preview_line_indices: set[int] = set()
        idx = 0
        while idx < len(lines):
            ly, ltxt = lines[idx]
            m_hdr = _NEXT_MONTH_HDR_RE.match(ltxt)
            if m_hdr:
                p_month = int(m_hdr.group(1)) if m_hdr.group(1) else ((label_month % 12) + 1)
                sec_lines = [ltxt]
                preview_line_indices.add(idx)
                prev_y = ly
                j = idx + 1
                while j < len(lines):
                    ny, ntxt = lines[j]
                    if prev_y - ny > 36.0:
                        break
                    if _CARD_STOP_RE.match(ntxt):
                        break
                    # 詳細カード（日時:〜）が始まったら翌月セクション終了
                    if re.match(r"^[・･\*＊]?(?:日時|日程)\s*[:：；;\.…・]", ntxt):
                        break
                    sec_lines.append(ntxt)
                    preview_line_indices.add(j)
                    prev_y = ny
                    j += 1
                preview_events.extend(
                    _parse_next_month_preview_lines(sec_lines, p_month, base_year, label_month)
                )
                idx = j
                continue
            idx += 1

        # 翌月予定以外の行から詳細カードのアンカーを検出
        anchor_idxs: list[int] = []
        for i, (y, txt) in enumerate(lines):
            if i in preview_line_indices:
                continue
            if _ANCHOR_START_RE.search(txt) and not _ONE_LINE_PREVIEW_RE.match(txt):
                anchor_idxs.append(i)

        for pos, a_idx in enumerate(anchor_idxs):
            prev_a = anchor_idxs[pos - 1] if pos > 0 else -1
            next_a = anchor_idxs[pos + 1] if pos + 1 < len(anchor_idxs) else len(lines)

            # 上方向へタイトル探索
            title_parts: list[str] = []
            is_support = False
            cur_y = lines[a_idx][0]
            j = a_idx - 1
            while j > prev_a and len(title_parts) < 2:
                if j in preview_line_indices:
                    break
                ly, ltxt = lines[j]
                if ly - cur_y > 44.0:
                    break
                if _INSTRUCTOR_LINE_RE.match(ltxt):
                    # タイトルと日時の間に講師行がある（ふじみじどうかん等）→飛ばして上を見る
                    cur_y = ly
                    j -= 1
                    continue
                if _NON_TITLE_RE.search(ltxt) or _NEXT_MONTH_HDR_RE.match(ltxt):
                    if "子育て支援センター" in ltxt:
                        is_support = True
                    break
                if re.search(
                    r"(?:ます|ください|しょう|ましょう|ですよ|です♪|終了|不可|同伴|持参|あります)[!！♪★☆。.]*$",
                    ltxt,
                ):
                    break
                if re.match(r"^[・･\*＊※]", ltxt) and not re.match(r"^・{3,}", ltxt):
                    break
                if re.match(r"^\d{1,2}日\([月火水木金土日]\)", ltxt):
                    break
                if re.match(r"^(?:\d{1,2}:\d{2}|終日|午前中|当日)", ltxt):
                    break

                if "◎" in ltxt:
                    is_support = True
                cleaned = _clean_title_line(ltxt)
                if cleaned and cleaned != "夏休み工作":
                    title_parts.insert(0, cleaned)
                    cur_y = ly
                    # サブタイトル（「(ももかわ)」「☆富士見おはなしの会☆」等）や短い折り返し行ならもう1行上も確認
                    if len(title_parts) == 1 and (
                        ltxt.startswith(("☆", "(", "（")) or len(cleaned) <= 8 or ltxt.endswith("の")
                    ):
                        j -= 1
                        continue
                    break
                j -= 1

            # 次のカードのタイトル開始位置を求めて本文の取り込み上限を決める
            next_card_start = next_a
            if next_a < len(lines):
                ny = lines[next_a][0]
                k = next_a - 1
                while k > a_idx and (lines[k][0] - ny) <= 44.0:
                    if k in preview_line_indices:
                        break
                    ktxt = lines[k][1]
                    if _INSTRUCTOR_LINE_RE.match(ktxt):
                        next_card_start = k
                        ny = lines[k][0]
                        k -= 1
                        continue
                    if _NON_TITLE_RE.search(ktxt) or _NEXT_MONTH_HDR_RE.match(ktxt):
                        break
                    if re.search(
                        r"(?:ます|ください|しょう|ましょう|終了|不可|同伴|持参)[!！♪★☆。.]*$",
                        ktxt,
                    ):
                        break
                    if re.match(r"^[・･\*＊※]", ktxt) and not re.match(r"^・{3,}", ktxt):
                        break
                    if re.match(r"^\d{1,2}日\([月火水木金土日]\)", ktxt):
                        break
                    next_card_start = k
                    ny = lines[k][0]
                    if ktxt.startswith(("☆", "(", "（")) or len(ktxt) <= 8:
                        k -= 1
                        continue
                    break

            body_lines = [lines[a_idx][1]]
            prev_y = lines[a_idx][0]
            for b in range(a_idx + 1, next_card_start):
                if b in preview_line_indices:
                    break
                by, btxt = lines[b]
                if prev_y - by > 38.0:
                    break
                if _NEXT_MONTH_HDR_RE.match(btxt) or _CARD_STOP_RE.match(btxt):
                    break
                body_lines.append(btxt)
                prev_y = by

            title = " ".join(title_parts)
            detail_events.extend(
                _parse_detail_card(
                    title=title,
                    body_lines=body_lines,
                    base_year=base_year,
                    base_month=label_month,
                    is_childcare_support=is_support,
                )
            )

    return detail_events, preview_events


def _to_raw_event_record(
    ev: JidokanParsedEvent,
    spec: JidokanFacilitySpec,
    pdf_url: str,
) -> RawEventRecord:
    facility: Optional[Facility] = resolve_facility("", hint_id=spec.facility_id)
    if ev.venue_override:
        resolved_override = resolve_facility(ev.venue_override)
        venue_name = ev.venue_override
        address = resolved_override.address if (resolved_override and resolved_override.address) else None
        facility_hint_id = resolved_override.id if resolved_override else None
    else:
        venue_name = facility.official_name if facility else spec.default_venue_name
        address = (facility.address if facility and facility.address else spec.default_address) or None
        facility_hint_id = spec.facility_id

    extra_urls: list[str] = []
    if spec.website_url:
        extra_urls.append(spec.website_url)
    # 公民館等の館外合同行事でも主催児童館の公式 Instagram を引き継ぐ
    if ev.venue_override and facility and facility.instagram_username:
        extra_urls.append(f"https://www.instagram.com/{facility.instagram_username}/")
    sub_links = _build_related_links(
        primary_url=pdf_url,
        facility=facility if not ev.venue_override else None,
        extra_related_urls=extra_urls,
    )

    categories = ["児童館"]
    if ev.is_childcare_support:
        categories.append("地域子育て支援センター")

    return RawEventRecord(
        source_type=SourceType.MAEBASHI_CITY_HP,
        source_url=pdf_url,
        raw_title=ev.title,
        event_date=ev.event_date,
        raw_venue_name=venue_name,
        raw_start_time=ev.start_time,
        raw_end_time=ev.end_time,
        raw_description=ev.summary,
        raw_target_age=ev.target_age,
        raw_categories=categories,
        requires_reservation=ev.requires_reservation,
        address=address,
        facility_hint_id=facility_hint_id,
        sub_source_urls=list(sub_links),
    )


def collect_jidokan_pdfs(
    window_start: date,
    window_end: date,
    reference_date: Optional[date] = None,
) -> list[RawEventRecord]:
    """
    前橋市「児童館一覧」ページから全7館の月別おたより PDF を収集し、
    対象期間 [window_start, window_end] 内のイベントを RawEventRecord として返す。
    """
    ref_date = reference_date or window_start
    page_html = _http_get_text(JIDOKAN_LIST_PAGE_URL)
    links = find_jidokan_newsletter_pdfs(page_html, base_url=JIDOKAN_LIST_PAGE_URL)

    # 施設ごとに全 PDF を解析し、当月詳細 PDF が存在する (year, month) はそちらを優先
    per_facility_details: dict[str, list[tuple[int, int, str, JidokanParsedEvent]]] = {}
    per_facility_previews: dict[str, list[tuple[str, JidokanParsedEvent]]] = {}
    facility_specs: dict[str, JidokanFacilitySpec] = {}

    for link in links:
        est_year = _infer_year_for_month(link.label_month, ref_date)
        # 対象ウィンドウと全く重ならない古い月・遠い月の PDF はスキップ（翌月予定分を考慮し前月まで許容）
        pdf_month_start = date(est_year, link.label_month, 1)
        next_m_year = est_year + (1 if link.label_month == 12 else 0)
        next_m = (link.label_month % 12) + 1
        pdf_horizon_end = date(next_m_year, next_m, 28)
        if pdf_horizon_end < window_start or pdf_month_start > window_end:
            continue

        try:
            pdf_bytes = _http_get_bytes(link.pdf_url)
        except Exception:
            continue

        details, previews = parse_jidokan_pdf_events(
            pdf_bytes=pdf_bytes,
            facility=link.facility,
            label_month=link.label_month,
            reference_date=ref_date,
        )
        fid = link.facility.facility_id
        facility_specs[fid] = link.facility
        for ev in details:
            per_facility_details.setdefault(fid, []).append((est_year, link.label_month, link.pdf_url, ev))
        for ev in previews:
            per_facility_previews.setdefault(fid, []).append((link.pdf_url, ev))

    records: list[RawEventRecord] = []
    for fid, spec in facility_specs.items():
        details_list = per_facility_details.get(fid, [])
        # 当月号の PDF から詳細が取れた (year, month) 集合
        covered_ym: set[tuple[int, int]] = set()
        # 同一イベントが前月号にも翌月詳細として載っている場合（日吉12月号の1月詳細など）は当月号 PDF を優先
        chosen_details: dict[tuple[date, str], tuple[bool, str, JidokanParsedEvent]] = {}

        for pdf_yr, pdf_mo, pdf_url, ev in details_list:
            if ev.event_date.month == pdf_mo:
                covered_ym.add((ev.event_date.year, ev.event_date.month))
            key = (ev.event_date, re.sub(r"[\s　・･◎★☆()（）]", "", ev.title))
            is_matching_month_pdf = ev.event_date.month == pdf_mo
            existing = chosen_details.get(key)
            if existing is None or (is_matching_month_pdf and not existing[0]):
                chosen_details[key] = (is_matching_month_pdf, pdf_url, ev)

        for _, pdf_url, ev in chosen_details.values():
            if window_start <= ev.event_date <= window_end:
                records.append(_to_raw_event_record(ev, spec, pdf_url))

        # 翌月予定プレビューは、まだ専用号 PDF が存在しない (year, month) だけ採用する
        seen_preview: set[tuple[date, str]] = set()
        for pdf_url, ev in per_facility_previews.get(fid, []):
            if (ev.event_date.year, ev.event_date.month) in covered_ym:
                continue
            if not (window_start <= ev.event_date <= window_end):
                continue
            key = (ev.event_date, re.sub(r"[\s　・･◎★☆()（）]", "", ev.title))
            if key in chosen_details or key in seen_preview:
                continue
            seen_preview.add(key)
            records.append(_to_raw_event_record(ev, spec, pdf_url))

    records.sort(key=lambda r: (r.event_date, r.raw_start_time or "99:99", r.raw_venue_name, r.raw_title))
    return records
