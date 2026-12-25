"""
前橋市公式ホームページ（イベントカレンダー JSON・子育て新着 JSON・詳細ページ HTML）コレクター
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from html import unescape
from html.parser import HTMLParser
import json
import re
import time
from typing import Any, Optional
import unicodedata
import urllib.parse

from ..facilities import resolve_facility
from ..models import RawEventRecord, SourceType
from ..normalizers.schedule_parser import extract_time_range
from .common import (
    NON_EVENT_TITLES,
    _build_related_links,
    _expand_date_span,
    _http_get_text,
    _infer_igoo_reservation,
    _parse_iso_date,
    _scrub_pii,
    _strip_html,
    _truncate_text,
    extract_instagram_urls_from_html,
)

CITY_CALENDAR_JSON_URL = "https://www.city.maebashi.gunma.jp/calendar.json"
CITY_KOSODATE_UPDATES_JSON_URL = "https://www.city.maebashi.gunma.jp/kosodate_kyoiku/index.update.json"

# 前橋市「子育て・教育」更新一覧のうち、すでに終了した開催報告・アーカイブ記事を除外するキーワード
CITY_PAST_REPORT_TITLE_PATTERNS: tuple[str, ...] = (
    "開催しました",
    "終了しました",
    "開催報告",
    "【記録・映像】",
)


# 前橋市公式カレンダーで明らかに子育て向けではない行政・大人向けイベントを除外
CITY_ADULT_ONLY_KEYWORDS: tuple[str, ...] = (
    "成人式",
    "二十歳のつどい",
    "はたちのつどい",
    "確定申告",
    "市民税",
    "県民税",
    "申告受付",
    "市税",
    "住民税",
    "税金",
    "納税",
    "市議会",
    "議会報告",
    "定例会",
    "選挙",
    "パブリックコメント",
    "審議会",
    "市民健康講座",
    "変形性",
    "生活習慣病",
    "認知症",
    "がん検診",
    "特定健診",
    "人間ドック",
    "男女共同参画",
    "意見交換",
    "市長との",
    "就職相談",
    "就活出張相談",
    "合同企業説明会",
    "事業者向け",
    "企業向け",
    "高齢者",
    "介護予防",
    "シニア",
    "成年後見",
    "相続",
    "遺言",
    "婚活",
    "献血",
    "防災講座",
    "創業",
    "空き家",
    "消費生活",
)

# 前橋市公式HPのうち、子育てイベントではない行政手続き部署のURLパターン
CITY_EXCLUDED_URL_PATTERNS: tuple[str, ...] = (
    "/soshiki/zaimu/",
    "/soshiki/gikai/",
    "/soshiki/senkyo/",
)

# 詳細ページの「対象」欄に大人限定が明記されている場合の除外キーワード
CITY_ADULT_TARGET_KEYWORDS: tuple[str, ...] = (
    "20歳以上",
    "18歳以上",
    "成人限定",
    "大人限定",
    "高校生以上",
    "65歳以上",
    "高齢者",
    "シニア",
)


@dataclass
class CityEventDetail:
    """前橋市公式HPの個別イベントページから抽出した詳細情報"""
    venue_text: str = ""
    date_time_text: str = ""
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    category_text: str = ""
    content_text: str = ""
    target_age_text: str = ""
    capacity_text: str = ""
    fee_text: str = ""
    registration_text: str = ""
    requires_reservation: Optional[bool] = None
    belongings_text: str = ""
    notes_text: str = ""
    instagram_urls: list[str] = field(default_factory=list)


class _MaebashiCityEventSummaryParser(HTMLParser):
    """前橋市公式HPの `<div class="event-summary">` 内の `<dl><dt>/<dd>` を抽出するパーサー"""

    def __init__(self) -> None:
        super().__init__()
        self._in_summary = False
        self._div_depth = 0
        self._in_dl = False
        self._current_tag: Optional[str] = None
        self._dt_parts: list[str] = []
        self._dd_parts: list[str] = []
        self._skip_dd = False
        self.items: list[tuple[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        attr_map = dict(attrs)
        classes = (attr_map.get("class") or "").split()
        if tag == "div":
            if not self._in_summary and "event-summary" in classes:
                self._in_summary = True
                self._div_depth = 1
                return
            if self._in_summary:
                self._div_depth += 1

        if not self._in_summary:
            return

        if tag == "dl":
            self._in_dl = True
            self._dt_parts = []
            self._dd_parts = []
        elif tag == "dt" and self._in_dl:
            self._current_tag = "dt"
        elif tag == "dd" and self._in_dl:
            if "inquiry-btn" in classes:
                self._skip_dd = True
            else:
                self._current_tag = "dd"
                if self._dd_parts:
                    self._dd_parts.append("\n")
        elif tag == "br" and self._current_tag == "dd":
            self._dd_parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if not self._in_summary:
            return
        if tag == "div":
            if self._current_tag == "dd":
                self._dd_parts.append("\n")
            self._div_depth -= 1
            if self._div_depth <= 0:
                self._in_summary = False
                self._div_depth = 0
            return

        if tag == "dt" and self._current_tag == "dt":
            self._current_tag = None
        elif tag == "dd":
            if self._skip_dd:
                self._skip_dd = False
            elif self._current_tag == "dd":
                self._current_tag = None
        elif tag == "dl" and self._in_dl:
            raw_dt = unescape("".join(self._dt_parts))
            norm_dt = re.sub(r"[\s　]+", "", unicodedata.normalize("NFKC", raw_dt))
            raw_dd = unescape("".join(self._dd_parts))
            dd_lines = [" ".join(line.split()) for line in raw_dd.splitlines()]
            clean_dd = "\n".join(line for line in dd_lines if line).strip()
            if norm_dt and clean_dd:
                self.items.append((norm_dt, clean_dd))
            self._in_dl = False

    def handle_data(self, data: str) -> None:
        if not self._in_summary or self._skip_dd or not self._current_tag:
            return
        if self._current_tag == "dt":
            self._dt_parts.append(data)
        elif self._current_tag == "dd":
            self._dd_parts.append(data)


class _MaebashiCityDetailTableParser(HTMLParser):
    """
    前橋市公式HPの `<table class="table event-table">` の最上位 `<tr>` から `<th>` / `<td>` を抽出するパーサー。
    `<td>` 内にネストされた `<table>`（全4回スケジュール表など）がある場合も、
    ネスト深度を追跡して外側の行を壊さずに読みやすいテキストとして取り込む。
    """

    def __init__(self) -> None:
        super().__init__()
        self._in_event_table = False
        self._table_depth = 0
        self._in_outer_tr = False
        self._current_outer_cell: Optional[str] = None
        self._th_parts: list[str] = []
        self._td_parts: list[str] = []
        self._nested_row_cells: list[str] = []
        self._nested_cell_parts: list[str] = []
        self._in_nested_cell = False
        self.rows: list[tuple[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        attr_map = dict(attrs)
        if tag == "table":
            classes = (attr_map.get("class") or "").split()
            if not self._in_event_table and "event-table" in classes:
                self._in_event_table = True
                self._table_depth = 1
            elif self._in_event_table:
                self._table_depth += 1
                if self._current_outer_cell == "td":
                    self._td_parts.append("\n")
            return

        if not self._in_event_table:
            return

        if self._table_depth == 1:
            if tag == "tr":
                self._in_outer_tr = True
                self._current_outer_cell = None
                self._th_parts = []
                self._td_parts = []
            elif tag in ("th", "td") and self._in_outer_tr:
                self._current_outer_cell = tag
            elif tag == "br" and self._current_outer_cell == "td":
                self._td_parts.append("\n")
        else:
            # ネストされた表（日程一覧など）は1行ごとに1ラインへ整形する
            if self._current_outer_cell == "td":
                if tag == "tr":
                    self._nested_row_cells = []
                elif tag in ("td", "th"):
                    self._in_nested_cell = True
                    self._nested_cell_parts = []
                elif tag == "br" and self._in_nested_cell:
                    self._nested_cell_parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag == "table" and self._in_event_table:
            self._table_depth -= 1
            if self._table_depth <= 0:
                self._in_event_table = False
                self._table_depth = 0
            elif self._current_outer_cell == "td":
                self._td_parts.append("\n")
            return

        if not self._in_event_table:
            return

        if self._table_depth == 1:
            if tag in ("p", "div", "li") and self._current_outer_cell == "td":
                self._td_parts.append("\n")
            elif tag == self._current_outer_cell:
                self._current_outer_cell = None
            elif tag == "tr" and self._in_outer_tr:
                raw_th = unescape("".join(self._th_parts))
                norm_th = re.sub(r"[\s　]+", "", unicodedata.normalize("NFKC", raw_th))
                raw_td = unescape("".join(self._td_parts))
                td_lines = [" ".join(line.split()) for line in raw_td.splitlines()]
                clean_td = "\n".join(line for line in td_lines if line).strip()
                if norm_th:
                    self.rows.append((norm_th, clean_td))
                self._in_outer_tr = False
                self._current_outer_cell = None
        else:
            if self._current_outer_cell == "td":
                if tag in ("td", "th") and self._in_nested_cell:
                    cell_text = " ".join("".join(self._nested_cell_parts).split()).strip()
                    if cell_text:
                        self._nested_row_cells.append(cell_text)
                    self._in_nested_cell = False
                    self._nested_cell_parts = []
                elif tag == "tr":
                    if self._nested_row_cells:
                        self._td_parts.append(" / ".join(self._nested_row_cells) + "\n")
                    self._nested_row_cells = []

    def handle_data(self, data: str) -> None:
        if not self._in_event_table or not self._current_outer_cell:
            return
        if self._table_depth > 1 and self._current_outer_cell == "td":
            if self._in_nested_cell:
                self._nested_cell_parts.append(data)
            return
        if self._current_outer_cell == "th":
            self._th_parts.append(data)
        elif self._current_outer_cell == "td":
            self._td_parts.append(data)


def _extract_free_layout_sections(html: str) -> tuple[str, list[tuple[str, str]]]:
    """
    前橋市公式HPのフリーレイアウト記事（`<div class="free-layout-area">`）から
    冒頭の説明文と `<h2>` 見出しごとのセクションを抽出する。
    """
    m = re.search(
        r'<div[^>]+class=["\'][^"\']*free-layout-area[^"\']*["\'][^>]*>(.*)',
        html,
        re.S | re.I,
    )
    if not m:
        return "", []

    chunk = m.group(1)
    # 問い合わせ先・関連イベント・フッター以前で打ち切る
    chunk = re.split(
        r'<div[^>]+class=["\'][^"\']*(?:toiawase|inquiry|footer)[^"\']*["\']|<section[^>]+id=["\']event-page-slider["\']',
        chunk,
        maxsplit=1,
        flags=re.I,
    )[0]

    parts = re.split(r"(<h2[^>]*>.*?</h2>)", chunk, flags=re.S | re.I)
    intro_raw = _strip_html(parts[0]) if parts else ""
    sections: list[tuple[str, str]] = []
    idx = 1
    while idx + 1 < len(parts):
        heading = re.sub(r"[\s　]+", "", unicodedata.normalize("NFKC", _strip_html(parts[idx])))
        body = _strip_html(parts[idx + 1])
        if heading and body:
            sections.append((heading, body))
        idx += 2

    return intro_raw, sections


def _clean_city_venue_text(raw_venue: str) -> str:
    """会場名先頭の『会場:』『開催場所:』等の冗長プレフィックスを除去する"""
    if not raw_venue:
        return ""
    cleaned = re.sub(r"^(?:開催場所・会場|開催場所|会場|場所)\s*[：:]\s*", "", raw_venue.strip())
    return " ".join(cleaned.split()).strip()


def _clean_city_registration_note(text: str) -> str:
    """申込欄に含まれる問い合わせ営業時間だけの定型注記を整理する"""
    if not text:
        return ""
    lines = []
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        if re.match(r"^[※＊]?\s*(?:お)?問い合わせは", s):
            continue
        if "個人情報は、本イベント以外には使用しません" in s:
            continue
        lines.append(s)
    return "\n".join(lines).strip()


def parse_city_event_detail_html(html: str) -> CityEventDetail:
    """前橋市公式HPの個別イベントページHTMLから開催時刻・会場・内容・対象・費用・申込等を抽出する"""
    detail = CityEventDetail()

    # 関連イベントスライダーやページ下部お問い合わせ欄は解析対象から除外
    trimmed_html = re.split(
        r'<section[^>]+id=["\']event-page-slider["\']|<div[^>]+class=["\'][^"\']*toiawase[^"\']*["\']',
        html,
        maxsplit=1,
        flags=re.I,
    )[0]

    # 1. イベント概要ブロック (<div class="event-summary">)
    summary_parser = _MaebashiCityEventSummaryParser()
    summary_parser.feed(trimmed_html)
    for label, value in summary_parser.items:
        if any(k in label for k in ("開催場所", "会場")):
            if not detail.venue_text:
                detail.venue_text = _clean_city_venue_text(value.splitlines()[0])
        elif any(k in label for k in ("開催日", "期間", "日時", "時間")):
            detail.date_time_text = value
            st, et = extract_time_range(value)
            if st:
                detail.start_time = st
                detail.end_time = et
        elif "種類分野" in label or "分野" in label:
            detail.category_text = " ".join(value.split())
        elif "申込" in label and not detail.registration_text:
            cleaned_reg = _clean_city_registration_note(_scrub_pii(value))
            detail.registration_text = cleaned_reg

    # 2. イベント詳細テーブル (<table class="table event-table">)
    table_parser = _MaebashiCityDetailTableParser()
    table_parser.feed(trimmed_html)
    for label, value in table_parser.rows:
        if not value:
            continue
        # 問い合わせ先・関連画像・関連ファイルは除外（電話番号・FAX等のPII防止）
        if any(k in label for k in ("問い合わせ", "問合せ", "連絡先", "関連画像", "関連ファイル")):
            continue
        if label in ("内容", "イベント内容", "概要"):
            detail.content_text = _scrub_pii(value)
        elif label in ("対象", "対象年齢", "対象者"):
            detail.target_age_text = " ".join(_scrub_pii(value).split())
        elif label == "定員":
            detail.capacity_text = " ".join(_scrub_pii(value).split())
        elif label in ("費用", "参加費", "料金", "入場料"):
            detail.fee_text = " ".join(_scrub_pii(value).split())
        elif any(k in label for k in ("申込", "受付", "予約")):
            cleaned_reg = _clean_city_registration_note(_scrub_pii(value))
            if cleaned_reg:
                detail.registration_text = cleaned_reg
        elif label in ("持ち物", "持参するもの"):
            detail.belongings_text = " ".join(_scrub_pii(value).split())
        elif label in ("確認事項", "その他", "備考", "注意事項"):
            detail.notes_text = " ".join(_scrub_pii(value).split())
        elif any(k in label for k in ("開催場所", "会場", "集合", "場所")) and not detail.venue_text:
            first_line = _scrub_pii(value).splitlines()[0] if _scrub_pii(value) else ""
            if first_line and not first_line.startswith("http"):
                detail.venue_text = _clean_city_venue_text(first_line)

    # 3. フリーレイアウト記事 (<div class="free-layout-area"> の <h2> セクション)
    if not detail.content_text and not table_parser.rows:
        intro_text, sections = _extract_free_layout_sections(trimmed_html)
        if intro_text:
            cleaned_intro_lines = [
                line
                for line in _scrub_pii(intro_text).splitlines()
                if not re.search(r"\(PDFファイル\s*[:：]", line)
            ]
            detail.content_text = "\n".join(cleaned_intro_lines).strip()
        for heading, body in sections:
            if any(k in heading for k in ("問合わせ", "問い合わせ", "問合せ", "連絡先", "参考リンク")):
                continue
            if heading in ("時間", "開催時間", "日時", "開催日時") and not detail.start_time:
                detail.date_time_text = body
                st, et = extract_time_range(body)
                if st:
                    detail.start_time = st
                    detail.end_time = et
            elif heading in ("場所", "会場", "開催場所") and not detail.venue_text:
                first_line = _scrub_pii(body).splitlines()[0] if _scrub_pii(body) else ""
                if first_line:
                    detail.venue_text = _clean_city_venue_text(first_line)
            elif heading in ("対象", "対象者", "対象年齢") and not detail.target_age_text:
                detail.target_age_text = " ".join(_scrub_pii(body).split())
            elif heading == "定員" and not detail.capacity_text:
                detail.capacity_text = " ".join(_scrub_pii(body).split())
            elif heading in ("費用", "参加費", "料金") and not detail.fee_text:
                detail.fee_text = " ".join(_scrub_pii(body).split())
            elif any(k in heading for k in ("申込", "予約", "受付")) and not detail.registration_text:
                cleaned_reg = _clean_city_registration_note(_scrub_pii(body))
                if cleaned_reg:
                    detail.registration_text = cleaned_reg
            elif heading in ("その他", "持ち物", "備考") and not detail.notes_text:
                detail.notes_text = " ".join(_scrub_pii(body).split())

    # 4. 概要欄から時刻が取れなかった場合、内容テキスト内の「日時：...」行から補完
    if not detail.start_time and detail.content_text:
        for line in detail.content_text.splitlines():
            if any(k in line for k in ("日時", "時間", "午前", "午後", "時〜", "時～", "時から")):
                st, et = extract_time_range(line)
                if st:
                    detail.start_time = st
                    detail.end_time = et
                    break

    if detail.registration_text:
        detail.requires_reservation = _infer_igoo_reservation(detail.registration_text)
    if detail.requires_reservation is None and detail.capacity_text:
        detail.requires_reservation = _infer_igoo_reservation(detail.capacity_text)

    # 本文領域（<main> 以降または event-summary / event-table / free-layout-area）から主催者 Instagram URL を抽出
    body_start = re.search(
        r'<main\b|<div[^>]+class=["\'][^"\']*(?:event-summary|free-layout-area)[^"\']*["\']|<table[^>]+class=["\'][^"\']*event-table[^"\']*["\']',
        trimmed_html,
        re.I,
    )
    body_fragment = trimmed_html[body_start.start() :] if body_start else trimmed_html
    detail.instagram_urls = extract_instagram_urls_from_html(body_fragment)

    return detail


def _is_city_event_excluded_by_detail(
    title: str,
    event_type: str,
    detail: Optional[CityEventDetail],
) -> bool:
    """前橋市公式詳細ページの情報から大人限定・非子育て行政イベントを除外判定する"""
    if detail is None:
        return False

    # 「こども・教育」カテゴリや子育て直接ワードがあれば残す
    category_and_title = f"{title} {event_type} {detail.category_text} {detail.target_age_text}"
    if any(k in category_and_title for k in CITY_ADULT_ONLY_KEYWORDS):
        return True

    target_norm = unicodedata.normalize("NFKC", detail.target_age_text or "")
    if target_norm:
        has_adult_only_target = any(k in target_norm for k in CITY_ADULT_TARGET_KEYWORDS)
        has_child_mention = any(
            k in target_norm
            for k in ("子ども", "子供", "こども", "親子", "乳幼児", "幼児", "未就学", "小学生", "赤ちゃん", "ベビー", "保護者", "子育て", "妊婦", "ママ", "パパ", "第一子")
        )
        if has_adult_only_target and not has_child_mention:
            return True

    return False


def _extract_city_multi_slot_time_note(date_time_text: str) -> str:
    """前橋市詳細ページの『日時』欄に複数時間帯がある場合（例: (1)10:00〜12:30 / (2)14:30〜17:00）に補足文字列を返す"""
    if not date_time_text:
        return ""
    slot_lines: list[str] = []
    for raw_line in date_time_text.splitlines():
        line = " ".join(raw_line.split()).strip()
        if not line:
            continue
        st, _ = extract_time_range(line)
        if st:
            slot_lines.append(line)
    if len(slot_lines) >= 2:
        return " / ".join(slot_lines)
    return ""


def _extract_city_event_dates(
    date_time_text: str,
    anchor_date: Optional[date] = None,
) -> list[date]:
    """
    前橋市公式詳細ページの『日時・開催日』テキストから開催日一覧を抽出する。
    令和N年M月D日 / YYYY年M月D日 / 年省略の M月D日（publish_datetime 等を基準に年補完）に対応。
    """
    if not date_time_text:
        return []
    norm = unicodedata.normalize("NFKC", date_time_text)
    found: set[date] = set()

    # 1. 令和N年M月D日（令和元年 = 2019年, 令和N年 = 2018 + N）
    for m in re.finditer(r"令和\s*(元|\d{1,2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日", norm):
        yr = 2019 if m.group(1) == "元" else 2018 + int(m.group(1))
        try:
            found.add(date(yr, int(m.group(2)), int(m.group(3))))
        except ValueError:
            pass

    # 2. 西暦 YYYY年M月D日
    for m in re.finditer(r"(20\d{2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日", norm):
        try:
            found.add(date(int(m.group(1)), int(m.group(2)), int(m.group(3))))
        except ValueError:
            pass

    if found:
        return sorted(found)

    # 3. 年省略の M月D日（例: 1月22日（金曜日））は基準日（公開日等）から最も自然な年を補完
    ref = anchor_date or date.today()
    for m in re.finditer(r"(?<!\d)(\d{1,2})\s*月\s*(\d{1,2})\s*日", norm):
        mo, dy = int(m.group(1)), int(m.group(2))
        try:
            cand = date(ref.year, mo, dy)
        except ValueError:
            continue
        if cand < ref - timedelta(days=7):
            try:
                cand = date(ref.year + 1, mo, dy)
            except ValueError:
                continue
        found.add(cand)

    return sorted(found)


def _normalize_city_title_key(title: str) -> str:
    return re.sub(r"[\s　]+", "", unicodedata.normalize("NFKC", title or "")).strip()


def _build_city_summary(
    detail: Optional[CityEventDetail],
    event_type: str,
    place: str,
    requires_reservation: Optional[bool],
) -> str:
    """前橋市公式詳細ページから抽出した内容・費用・定員・申込等を読みやすい概要文へ整形する"""
    if detail and (
        detail.content_text
        or detail.fee_text
        or detail.capacity_text
        or detail.belongings_text
        or detail.notes_text
        or detail.registration_text
    ):
        parts: list[str] = []
        if detail.content_text:
            parts.append(_truncate_text(detail.content_text, max_chars=800))
        meta_lines: list[str] = []
        multi_slot_note = _extract_city_multi_slot_time_note(detail.date_time_text)
        if multi_slot_note:
            meta_lines.append(f"時間: {_truncate_text(multi_slot_note, max_chars=200)}")
        if detail.capacity_text:
            meta_lines.append(f"定員: {_truncate_text(detail.capacity_text, max_chars=180)}")
        if detail.fee_text:
            meta_lines.append(f"費用: {_truncate_text(detail.fee_text, max_chars=250)}")
        if detail.belongings_text:
            meta_lines.append(f"持ち物: {_truncate_text(detail.belongings_text, max_chars=400)}")
        if detail.notes_text:
            meta_lines.append(f"補足: {_truncate_text(detail.notes_text, max_chars=300)}")
        if detail.registration_text:
            compact_reg = " ".join(detail.registration_text.split())
            meta_lines.append(f"申込: {_truncate_text(compact_reg, max_chars=300)}")
        if meta_lines:
            parts.append("\n".join(meta_lines))
        return "\n\n".join(parts)

    description_parts = []
    if event_type:
        description_parts.append(f"区分: {event_type}")
    if place:
        description_parts.append(f"会場: {place}")
    if requires_reservation is True:
        description_parts.append("事前申込が必要です。詳細は前橋市公式ページをご確認ください。")
    elif requires_reservation is False:
        description_parts.append("詳細は前橋市公式ページをご確認ください。")
    return " / ".join(description_parts)


def collect_city_calendar_json(
    window_start: date,
    window_end: date,
    fetch_details: bool = True,
    detail_delay_seconds: float = 0.2,
) -> list[RawEventRecord]:
    """1. 前橋市公式HP calendar.json + 個別イベント詳細ページから実イベントを収集"""
    raw_text = _http_get_text(CITY_CALENDAR_JSON_URL)
    items = json.loads(raw_text)
    if not isinstance(items, list):
        return []

    detail_cache: dict[str, Optional[CityEventDetail]] = {}
    records: list[RawEventRecord] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        title = str(item.get("page_name") or "").strip()
        url = str(item.get("url") or "").strip()
        if not title or not url:
            continue
        if any(k in title for k in NON_EVENT_TITLES):
            continue
        if any(pat in url for pat in CITY_EXCLUDED_URL_PATTERNS):
            continue

        event_meta = item.get("event") if isinstance(item.get("event"), dict) else {}
        place = _clean_city_venue_text(str(event_meta.get("event_place") or ""))
        event_type = str(event_meta.get("event_type_name") or "").strip()
        fields = event_meta.get("event_fields") if isinstance(event_meta.get("event_fields"), list) else []
        field_names = [str(f) for f in fields if f]

        combined_check = f"{title} {place} {event_type} {' '.join(field_names)}"
        if any(k in combined_check for k in CITY_ADULT_ONLY_KEYWORDS):
            continue

        date_list = item.get("date_list") if isinstance(item.get("date_list"), list) else []
        expanded_dates: set[date] = set()
        for pair in date_list:
            if isinstance(pair, list) and len(pair) >= 1:
                sd = _parse_iso_date(str(pair[0]))
                ed = _parse_iso_date(str(pair[1])) if len(pair) >= 2 and pair[1] else sd
                if sd and ed:
                    for d in _expand_date_span(sd, ed, window_start, window_end):
                        expanded_dates.add(d)

        if not expanded_dates:
            continue

        # 個別イベント詳細ページを取得（同一URLはキャッシュして重複通信を防ぐ）
        detail: Optional[CityEventDetail] = None
        if fetch_details:
            if url not in detail_cache:
                if detail_cache and detail_delay_seconds > 0:
                    time.sleep(detail_delay_seconds)
                try:
                    detail_html = _http_get_text(url)
                    detail_cache[url] = parse_city_event_detail_html(detail_html)
                except Exception:
                    detail_cache[url] = None
            detail = detail_cache[url]

        if _is_city_event_excluded_by_detail(title, event_type, detail):
            continue

        # 予約要否（前橋市公式JSONの event_proposal_flag を優先、未設定時は詳細ページから補完）
        proposal_flag = event_meta.get("event_proposal_flag")
        requires_reservation: Optional[bool] = None
        if proposal_flag in (1, "1", True):
            requires_reservation = True
        elif proposal_flag in (0, "0", False):
            requires_reservation = False
        elif detail and detail.requires_reservation is not None:
            requires_reservation = detail.requires_reservation

        # 会場名の解決（#9修正）:
        # 1. calendar.json の event_place または詳細ページの会場が取れていれば、その文字列のみで施設解決し
        #    未登録施設の場合はタイトル側の主催施設名（例:【中央公民館】）で絶対に上書きしない。
        # 2. どちらからも会場が取得できなかった場合のみ、タイトル先頭の【○○】等へフォールバックする。
        explicit_place = place or (detail.venue_text if detail and detail.venue_text else "")
        if explicit_place:
            facility = resolve_facility(explicit_place)
            venue_name = facility.official_name if facility else explicit_place
        else:
            m_venue = re.match(r"【([^】]+)】", title)
            fallback_place = m_venue.group(1).strip() if m_venue else "前橋市内"
            facility = resolve_facility(fallback_place) or resolve_facility(title)
            venue_name = facility.official_name if facility else fallback_place

        address = facility.address if (facility and facility.address) else None
        start_time = detail.start_time if detail else None
        end_time = detail.end_time if detail else None
        raw_target_age = detail.target_age_text if detail and detail.target_age_text else ""
        description = _build_city_summary(detail, event_type, venue_name, requires_reservation)

        categories: list[str] = []
        if event_type:
            categories.append(event_type)
        if detail and detail.category_text:
            for part in re.split(r"[/／・]", detail.category_text):
                p = part.strip()
                if p and p not in categories:
                    categories.append(p)

        sub_links = _build_related_links(
            primary_url=url,
            extracted_instagram_urls=detail.instagram_urls if detail else None,
            facility=facility,
        )

        for ev_date in sorted(expanded_dates):
            records.append(
                RawEventRecord(
                    source_type=SourceType.MAEBASHI_CITY_HP,
                    source_url=url,
                    raw_title=title,
                    event_date=ev_date,
                    raw_venue_name=venue_name,
                    raw_start_time=start_time,
                    raw_end_time=end_time,
                    raw_description=description,
                    raw_target_age=raw_target_age,
                    raw_categories=categories,
                    requires_reservation=requires_reservation,
                    address=address,
                    facility_hint_id=facility.id if facility else None,
                    sub_source_urls=list(sub_links),
                )
            )

    return records


def collect_city_kosodate_updates_json(
    window_start: date,
    window_end: date,
    exclude_titles: Optional[set[str]] = None,
    fetch_details: bool = True,
    detail_delay_seconds: float = 0.2,
) -> list[RawEventRecord]:
    """
    1b. 前橋市公式HP『子育て・教育』更新一覧 JSON (kosodate_kyoiku/index.update.json) から
    calendar.json 未登録の「イベント情報」タグ付き記事を補完収集する。
    """
    raw_text = _http_get_text(CITY_KOSODATE_UPDATES_JSON_URL)
    items = json.loads(raw_text)
    if not isinstance(items, list):
        return []

    excluded_title_keys = {_normalize_city_title_key(t) for t in (exclude_titles or set())}
    min_publish_date = window_start - timedelta(days=180)

    detail_cache: dict[str, Optional[CityEventDetail]] = {}
    records: list[RawEventRecord] = []

    for item in items:
        if not isinstance(item, dict):
            continue
        title = str(item.get("page_name") or "").strip()
        url = str(item.get("url") or "").strip()
        if not title or not url:
            continue

        tags = [
            str(t.get("tag_name") or "").strip()
            for t in (item.get("tag") or [])
            if isinstance(t, dict)
        ]
        if "イベント情報" not in tags:
            continue

        if _normalize_city_title_key(title) in excluded_title_keys:
            continue
        if any(k in title for k in NON_EVENT_TITLES):
            continue
        if any(k in title for k in CITY_PAST_REPORT_TITLE_PATTERNS):
            continue
        if any(k in title for k in CITY_ADULT_ONLY_KEYWORDS):
            continue
        if any(pat in url for pat in CITY_EXCLUDED_URL_PATTERNS):
            continue

        publish_date = _parse_iso_date(str(item.get("publish_datetime") or ""))
        if publish_date and publish_date < min_publish_date:
            continue

        detail: Optional[CityEventDetail] = None
        if fetch_details:
            if url not in detail_cache:
                if detail_cache and detail_delay_seconds > 0:
                    time.sleep(detail_delay_seconds)
                try:
                    detail_html = _http_get_text(url)
                    detail_cache[url] = parse_city_event_detail_html(detail_html)
                except Exception:
                    detail_cache[url] = None
            detail = detail_cache[url]

        if detail is None:
            continue
        if _is_city_event_excluded_by_detail(title, "イベント情報", detail):
            continue

        raw_dates = _extract_city_event_dates(detail.date_time_text, anchor_date=publish_date or window_start)
        in_window_dates = [d for d in raw_dates if window_start <= d <= window_end]
        if not in_window_dates:
            continue

        explicit_place = detail.venue_text or ""
        if explicit_place:
            facility = resolve_facility(explicit_place)
            venue_name = facility.official_name if facility else explicit_place
        else:
            m_venue = re.match(r"【([^】]+)】", title)
            fallback_place = m_venue.group(1).strip() if m_venue else "前橋市内"
            facility = resolve_facility(fallback_place) or resolve_facility(title)
            venue_name = facility.official_name if facility else fallback_place

        address = facility.address if (facility and facility.address) else None
        description = _build_city_summary(detail, "こども・教育", venue_name, detail.requires_reservation)

        categories: list[str] = ["こども・教育"]
        for t in tags:
            if t and t not in ("お知らせ", "イベント情報", "募集情報") and t not in categories:
                categories.append(t)
        if detail.category_text:
            for part in re.split(r"[/／・]", detail.category_text):
                p = part.strip()
                if p and p not in categories:
                    categories.append(p)

        sub_links = _build_related_links(
            primary_url=url,
            extracted_instagram_urls=detail.instagram_urls,
            facility=facility,
        )

        for ev_date in in_window_dates:
            records.append(
                RawEventRecord(
                    source_type=SourceType.MAEBASHI_CITY_HP,
                    source_url=url,
                    raw_title=title,
                    event_date=ev_date,
                    raw_venue_name=venue_name,
                    raw_start_time=detail.start_time,
                    raw_end_time=detail.end_time,
                    raw_description=description,
                    raw_target_age=detail.target_age_text or "",
                    raw_categories=categories,
                    requires_reservation=detail.requires_reservation,
                    address=address,
                    facility_hint_id=facility.id if facility else None,
                    sub_source_urls=list(sub_links),
                )
            )

    return records
