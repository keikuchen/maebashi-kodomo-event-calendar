"""
前橋市の公式サイトからリアルタイムで実在イベントのみを収集するライブコレクター群。
※本番データにダミー（シード）データを混入させないため、取得失敗時はシードへフォールバックせず
  該当ソースをスキップしてエラー情報を記録する。

対象ソース（すべて公式の構造化エンドポイント）:
1. 前橋市公式HP イベントカレンダー JSON: https://www.city.maebashi.gunma.jp/calendar.json
2. 前橋市子育てひろば（元気21）公式 RSS: https://kosodate-hiroba.jp/events/feed/
3. まえばし igoo FullCalendar AJAX JSON: https://www.igoo.info/wp/wp-admin/admin-ajax.php?action=eventorganiser-fullcal
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta
from email.utils import parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser
import json
import re
import time
from typing import Any, Optional
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from .facilities import Facility, resolve_facility
from .models import RawEventRecord, SourceType
from .pdf_text import extract_pdf_positioned_spans, extract_pdf_text
from .scrapers.igoo_scraper import is_child_friendly_event
from .scrapers.shakyo_scraper import expand_schedule_rule, extract_time_range

USER_AGENT = "MaebashiKosodateCalendarBot/1.0 (+https://github.com/keikuchen/maebashi-kodomo-event-calendar)"

CITY_CALENDAR_JSON_URL = "https://www.city.maebashi.gunma.jp/calendar.json"
CITY_KOSODATE_UPDATES_JSON_URL = "https://www.city.maebashi.gunma.jp/kosodate_kyoiku/index.update.json"
KOSODATE_HIROBA_FEED_URL = "https://kosodate-hiroba.jp/events/feed/"
KOSODATE_HIROBA_NEWS_FEED_URL = "https://kosodate-hiroba.jp/feed/"
SHAKYO_KOSODATE_SALON_PAGE_URL = "https://www.mae-shakyo.or.jp/kodomo/folder108/kosodate_salon.html"
SHAKYO_KODOMO_SHOKUDO_PAGE_URL = "https://www.mae-shakyo.or.jp/kodomo/kodomo-shokudou/post.html"
IGOO_FULLCAL_BASE_URL = "https://www.igoo.info/wp/wp-admin/admin-ajax.php"

# 前橋市「子育て・教育」更新一覧のうち、すでに終了した開催報告・アーカイブ記事を除外するキーワード
CITY_PAST_REPORT_TITLE_PATTERNS: tuple[str, ...] = (
    "開催しました",
    "終了しました",
    "開催報告",
    "【記録・映像】",
)

# 休館日など「イベントではないお知らせ」を除外するキーワード
NON_EVENT_TITLES: tuple[str, ...] = (
    "休館日",
    "休園日",
    "年末年始休業",
    "定休日",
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
class LiveCollectionResult:
    records: list[RawEventRecord] = field(default_factory=list)
    source_counts: dict[str, int] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


_TRANSIENT_HTTP_STATUS_CODES: frozenset[int] = frozenset({429, 500, 502, 503, 504})


def _http_get_raw(
    url: str,
    accept: str,
    timeout: float = 20.0,
    max_attempts: int = 3,
    backoff_seconds: float = 1.5,
) -> bytes:
    """一時的なネットワーク障害・5xx/429 に限り指数バックオフでリトライし、403/404 等は即座に送出する"""
    last_exc: Optional[BaseException] = None
    for attempt in range(1, max_attempts + 1):
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": accept,
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if exc.code not in _TRANSIENT_HTTP_STATUS_CODES or attempt >= max_attempts:
                raise
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_exc = exc
            if attempt >= max_attempts:
                raise
        time.sleep(backoff_seconds * (2 ** (attempt - 1)))
    assert last_exc is not None
    raise last_exc


def _http_get_text(url: str, timeout: float = 20.0) -> str:
    raw = _http_get_raw(
        url,
        accept="application/json, application/xml, text/xml, text/html, */*",
        timeout=timeout,
    )
    return raw.decode("utf-8", errors="replace")


def _http_get_bytes(url: str, timeout: float = 25.0) -> bytes:
    return _http_get_raw(
        url,
        accept="application/pdf, */*",
        timeout=timeout,
    )


def _strip_html(html_text: str) -> str:
    if not html_text:
        return ""
    cleaned = re.sub(r"<script.*?</script>|<style.*?</style>", " ", html_text, flags=re.S | re.I)
    cleaned = re.sub(r"<br\s*/?>|</p>|</div>|</li>", "\n", cleaned, flags=re.I)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = unescape(cleaned)
    lines = [" ".join(line.split()) for line in cleaned.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def _parse_iso_date(date_str: str) -> Optional[date]:
    m = re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})", date_str.strip())
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def _parse_jp_date(text: str) -> Optional[date]:
    m = re.search(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日", text)
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def _extract_iso_time(dt_str: str) -> Optional[str]:
    m = re.search(r"T(\d{2}:\d{2})", dt_str)
    if not m:
        return None
    hhmm = m.group(1)
    if hhmm == "00:00":
        return None
    return hhmm


def _expand_date_span(start_d: date, end_d: date, window_start: date, window_end: date, max_days: int = 14) -> list[date]:
    """開催期間が長い展示等を過剰展開しないよう、期間が長すぎる場合は開始日のみ等へ制御する"""
    if end_d < start_d:
        end_d = start_d
    span = (end_d - start_d).days + 1
    if span > max_days:
        # 長期展示・キャンペーン等はウィンドウ内に収まる開始日（または期間中なら1日だけ）に代表化
        if window_start <= start_d <= window_end:
            return [start_d]
        return []
    days: list[date] = []
    cur = start_d
    while cur <= end_d:
        if window_start <= cur <= window_end:
            days.append(cur)
        cur += timedelta(days=1)
    return days


# サイト共通ナビゲーション・汎用Instagramパスの除外セット（主催者アカウントのみを抽出するため）
_INSTAGRAM_EXCLUDED_FIRST_SEGMENTS: frozenset[str] = frozenset(
    {
        "explore",
        "accounts",
        "about",
        "legal",
        "developer",
        "developers",
        "share",
        "sharer",
        "stories",
        "direct",
        "igoo_maebashi",
    }
)


def _normalize_instagram_url(raw_url: str) -> Optional[str]:
    """Instagram URL を正規化し、主催者アカウントまたは投稿URLのみを返す（汎用パス・ポータル公式は除外）"""
    if not raw_url:
        return None
    cleaned = unescape(raw_url).strip().rstrip(".,;:)）]」』")
    m = re.match(
        r"^https?://(?:www\.)?instagram\.com/([^/?#]+)(?:/([^/?#]+))?",
        cleaned,
        re.I,
    )
    if not m:
        return None
    seg1 = m.group(1).strip()
    seg2 = (m.group(2) or "").strip()
    seg1_lower = seg1.lower()
    if seg1_lower in _INSTAGRAM_EXCLUDED_FIRST_SEGMENTS:
        return None
    if seg1_lower in ("p", "reel", "reels"):
        if seg2 and re.fullmatch(r"[A-Za-z0-9_\-]{4,40}", seg2):
            return f"https://www.instagram.com/{seg1_lower}/{seg2}/"
        return None
    if re.fullmatch(r"[A-Za-z0-9._]{2,40}", seg1):
        return f"https://www.instagram.com/{seg1}/"
    return None


def extract_instagram_urls_from_html(html_fragment: str) -> list[str]:
    """イベント詳細本文 HTML 断片から主催者の Instagram URL 一覧を重複なく抽出する"""
    if not html_fragment:
        return []
    found: list[str] = []
    seen_lower: set[str] = set()
    for match in re.finditer(r"https?://(?:www\.)?instagram\.com/[^\s\"'<>()（）「」]+", html_fragment, re.I):
        norm = _normalize_instagram_url(match.group(0))
        if norm and norm.lower() not in seen_lower:
            seen_lower.add(norm.lower())
            found.append(norm)
    return found


# 前橋市社会福祉協議会『子育てサロン一覧表』掲載サロンの公式確認済み関連リンク
# （サロン名正規化キー -> 関連URLタプル。今後アカウント・公式サイトが見つかり次第追記可能）
SHAKYO_SALON_RELATED_LINKS: dict[str, tuple[str, ...]] = {
    "下川淵地区子育てサロン": ("https://www.instagram.com/simokawafuchi_kosodatesalon/",),
    "まちなか子育てサロン": ("https://www.instagram.com/omotyahakuroda/",),
    "子育てサロン ゆるいく": ("https://www.facebook.com/yuruikugunma/",),
    "サマンサ": ("https://www.npo-ccm.org/",),
    "堀之下ベース": ("https://horinoshita.com/",),
}


def _build_related_links(
    primary_url: str,
    extracted_instagram_urls: Optional[list[str]] = None,
    facility: Optional[Facility] = None,
    extra_related_urls: Optional[list[str]] = None,
) -> list[str]:
    """HTML抽出の主催者Instagramリンク＋個別確認済み関連URL＋施設マスターの公式Instagramを統合して返す"""
    links: list[str] = []
    seen_lower: set[str] = {primary_url.lower()} if primary_url else set()

    for u in extracted_instagram_urls or []:
        norm = _normalize_instagram_url(u)
        if norm and norm.lower() not in seen_lower:
            seen_lower.add(norm.lower())
            links.append(norm)

    for u in extra_related_urls or []:
        cleaned = (u or "").strip()
        if not cleaned.startswith(("http://", "https://")):
            continue
        if "instagram.com" in cleaned.lower():
            cleaned = _normalize_instagram_url(cleaned) or ""
        if cleaned and cleaned.lower() not in seen_lower:
            seen_lower.add(cleaned.lower())
            links.append(cleaned)

    has_instagram = any("instagram.com" in u.lower() for u in links)
    if not has_instagram and facility and facility.instagram_username:
        fac_url = _normalize_instagram_url(f"https://www.instagram.com/{facility.instagram_username}/")
        if fac_url and fac_url.lower() not in seen_lower:
            seen_lower.add(fac_url.lower())
            links.append(fac_url)

    return links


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


@dataclass
class KosodateHirobaEventDetail:
    """前橋市子育てひろば『親子元気ルームだより』PDF から抽出したイベント詳細"""
    title_key: str = ""
    month_day: Optional[tuple[int, int]] = None
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    time_text: str = ""
    description: str = ""
    staff_text: str = ""
    capacity_text: str = ""
    reservation_note: str = ""
    schedule_note: str = ""
    requires_reservation: Optional[bool] = None
    source_news_url: Optional[str] = None


_HIROBA_BLOCK_BOUNDARY_KEYWORDS: tuple[str, ...] = (
    "前橋市本町",
    "前橋プラザ元気",
    "ミヤケン元気",
    "オンライン予約",
    "利用時間",
    "ご利用にあたって",
    "制作キット",
    "年末年始休館日",
    "水曜日休館",
    "親子元気ルームは",
    "親子元気ルームでは",
    "今月の手あそび",
    "WANPUG",
    "子育てひろばHP",
    "Twitter",
)

_HIROBA_CARD_START_HINTS: tuple[str, ...] = (
    "ハローワーク",
    "ぐんま保育士",
    "乳幼児期の睡眠",
    "子育て相談員による",
)

_HIROBA_STANDALONE_HEADINGS: frozenset[str] = frozenset(
    {
        "就活出張相談",
        "親子睡眠講座のお知らせ",
        "親子睡眠講座",
        "保育の仕事相談コーナー",
        "子育て相談",
    }
)


def _is_hiroba_boundary_line(line: str) -> bool:
    norm = unicodedata.normalize("NFKC", line).strip()
    if not norm:
        return True
    if norm in _HIROBA_STANDALONE_HEADINGS:
        return True
    if re.fullmatch(r"20\d{2}年\d{1,2}月号", norm):
        return True
    if any(k in norm for k in _HIROBA_BLOCK_BOUNDARY_KEYWORDS):
        return True
    return False


def _infer_hiroba_title_key(block_text: str) -> str:
    if "子育て相談" in block_text:
        return "子育て相談"
    if "睡眠" in block_text:
        return "親子睡眠講座"
    if "ハローワーク" in block_text or "職業相談" in block_text:
        return "就活出張相談"
    if "保育の仕事" in block_text or "保育士・保育所支援センター" in block_text:
        return "保育の仕事相談コーナー"
    return ""


def _clean_hiroba_note(text: str) -> str:
    cleaned = _scrub_pii(text)
    cleaned = re.sub(r"[《〈（(]\s*[》〉）)]", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def parse_kosodate_hiroba_newsletter_text(
    pdf_text: str,
    source_news_url: Optional[str] = None,
) -> tuple[str, list[KosodateHirobaEventDetail]]:
    """
    前橋市子育てひろば『親子元気ルームだより』PDF テキストから
    対象年齢表記と各イベント（子育て相談・親子睡眠講座・就活出張相談・保育の仕事相談コーナー等）の
    開催時刻・内容・定員・予約要否を抽出する。
    """
    lines = [line.strip() for line in pdf_text.splitlines() if line.strip()]
    if not lines:
        return ("0歳〜未就学児と保護者", [])

    full_norm = unicodedata.normalize("NFKC", "\n".join(lines))
    if re.search(r"0\s*[～〜~\-－]\s*2\s*歳", full_norm):
        room_target_age = "0歳〜2歳と保護者（親子元気ルーム）"
    else:
        room_target_age = "0歳〜未就学児と保護者"

    details: list[KosodateHirobaEventDetail] = []
    used_indices: set[int] = set()

    for idx, line in enumerate(lines):
        if "■日時" not in unicodedata.normalize("NFKC", line):
            continue

        # 前方（説明文・講師/相談員行）を最大5行さかのぼって収集
        start_idx = idx
        for back in range(idx - 1, max(-1, idx - 6), -1):
            if back in used_indices:
                break
            cand = lines[back]
            cand_norm = unicodedata.normalize("NFKC", cand)
            if _is_hiroba_boundary_line(cand):
                break
            if any(k in cand_norm for k in ("※毎月", "お申し込みをお願い", "電話予約をお願い", "TEL", "☎", "《")):
                break
            start_idx = back
            if any(cand_norm.startswith(h) for h in _HIROBA_CARD_START_HINTS):
                break

        # 後方（複数時間帯・定員・予約案内・定期開催注記）を最大6行収集
        end_idx = idx
        for fwd in range(idx + 1, min(len(lines), idx + 7)):
            cand = lines[fwd]
            cand_norm = unicodedata.normalize("NFKC", cand)
            if _is_hiroba_boundary_line(cand):
                break
            if "■日時" in cand_norm:
                break
            if any(cand_norm.startswith(h) for h in _HIROBA_CARD_START_HINTS):
                break
            end_idx = fwd
            if any(k in cand_norm for k in ("※毎月", "お申し込みをお願い", "《TEL", "《電話")):
                break

        for u in range(start_idx, end_idx + 1):
            used_indices.add(u)

        block_lines = lines[start_idx : end_idx + 1]
        block_text = "\n".join(block_lines)
        dt_rel_idx = idx - start_idx

        # 開催日時・複数時間帯の抽出（■日時行 + 直後の時刻専用行）
        time_source_lines = [block_lines[dt_rel_idx]]
        consumed_rel: set[int] = {dt_rel_idx}
        if dt_rel_idx + 1 < len(block_lines):
            next_line_norm = unicodedata.normalize("NFKC", block_lines[dt_rel_idx + 1])
            if re.search(r"\d{1,2}\s*:\s*\d{2}\s*[～〜~\-－]\s*\d{1,2}\s*:\s*\d{2}", next_line_norm):
                time_source_lines.append(block_lines[dt_rel_idx + 1])
                consumed_rel.add(dt_rel_idx + 1)

        time_chunk = unicodedata.normalize("NFKC", " ".join(time_source_lines))
        m_md = re.search(r"(\d{1,2})\s*/\s*(\d{1,2})", time_chunk)
        if not m_md:
            m_md = re.search(r"(\d{1,2})\s*月\s*(\d{1,2})\s*日", time_chunk)
        month_day = (int(m_md.group(1)), int(m_md.group(2))) if m_md else None

        slots = re.findall(
            r"(\d{1,2})\s*:\s*(\d{2})\s*[～〜~\-－]\s*(\d{1,2})\s*:\s*(\d{2})",
            time_chunk,
        )
        start_time: Optional[str] = None
        end_time: Optional[str] = None
        time_text = ""
        if len(slots) >= 2:
            formatted_slots = [
                f"{int(h1):02d}:{m1}〜{int(h2):02d}:{m2}"
                for h1, m1, h2, m2 in slots
            ]
            start_time = f"{int(slots[0][0]):02d}:{slots[0][1]}"
            end_time = f"{int(slots[0][2]):02d}:{slots[0][3]}"
            time_text = " / ".join(formatted_slots)
        elif len(slots) == 1:
            start_time = f"{int(slots[0][0]):02d}:{slots[0][1]}"
            end_time = f"{int(slots[0][2]):02d}:{slots[0][3]}"
        else:
            start_time, end_time = extract_time_range(time_chunk)

        # 講師・相談員・定員・開催注記・申込案内・本文を仕分け
        desc_lines: list[str] = []
        staff_lines: list[str] = []
        capacity_lines: list[str] = []
        reservation_lines: list[str] = []
        schedule_lines: list[str] = []

        for r_idx, b_line in enumerate(block_lines):
            if r_idx in consumed_rel:
                continue
            b_norm = unicodedata.normalize("NFKC", b_line)
            if "上記カレンダーをご参照" in b_norm:
                continue
            if re.fullmatch(r"[《〈]\s*(?:TEL|電話)?[\d\-ー−]+\s*[》〉]", b_norm, re.I):
                continue
            if b_norm.startswith(("■講師", "■相談員")):
                staff_lines.append(b_line.lstrip("■").strip())
            elif staff_lines and r_idx < dt_rel_idx and b_norm.startswith(("〔", "[", "(", "（")):
                staff_lines[-1] = f"{staff_lines[-1]} {b_line}"
            elif b_norm.startswith("定員"):
                capacity_lines.append(re.sub(r"^定員\s*[：:]\s*", "", b_norm).strip())
            elif b_norm.startswith("※毎月"):
                schedule_lines.append(b_line.lstrip("※").strip())
            elif r_idx > dt_rel_idx and any(k in b_norm for k in ("予約", "お申し込み", "お申込み", "申込", "電話")):
                cleaned_res = _clean_hiroba_note(b_line)
                if cleaned_res:
                    reservation_lines.append(cleaned_res)
            elif r_idx < dt_rel_idx:
                desc_lines.append(b_line)
            else:
                cleaned_extra = _clean_hiroba_note(b_line)
                if cleaned_extra:
                    reservation_lines.append(cleaned_extra)

        reservation_note = "".join(reservation_lines).strip()
        # 予約要否の判定（予約制・電話予約・お申し込み等の文言があれば True）
        requires_reservation: Optional[bool] = _infer_igoo_reservation(
            f"{' '.join(capacity_lines)} {reservation_note}"
        )
        if requires_reservation is None and any(
            k in f"{' '.join(capacity_lines)} {reservation_note}"
            for k in ("電話予約", "予約制", "お申し込みをお願い", "お申込みをお願い")
        ):
            requires_reservation = True

        details.append(
            KosodateHirobaEventDetail(
                title_key=_infer_hiroba_title_key(block_text),
                month_day=month_day,
                start_time=start_time,
                end_time=end_time,
                time_text=time_text,
                description=_clean_hiroba_note("".join(desc_lines)),
                staff_text=_clean_hiroba_note(" / ".join(staff_lines)),
                capacity_text=_clean_hiroba_note(" / ".join(capacity_lines)),
                reservation_note=reservation_note,
                schedule_note=_clean_hiroba_note(" / ".join(schedule_lines)),
                requires_reservation=requires_reservation,
                source_news_url=source_news_url,
            )
        )

    return (room_target_age, details)


def _infer_newsletter_year_month(
    title: str,
    pub_date_str: str,
    pdf_text: str = "",
) -> Optional[tuple[int, int]]:
    """『親子元気ルームだより【1月号】』のタイトル・公開日・PDF本文から対象 (year, month) を特定"""
    # PDF本文に「2027年1月号」があれば最優先で信頼
    m_pdf = re.search(r"(20\d{2})\s*年\s*(\d{1,2})\s*月号", unicodedata.normalize("NFKC", pdf_text))
    if m_pdf:
        return (int(m_pdf.group(1)), int(m_pdf.group(2)))

    m_title = re.search(r"(\d{1,2})\s*月号", unicodedata.normalize("NFKC", title))
    if not m_title:
        return None
    target_month = int(m_title.group(1))
    if not (1 <= target_month <= 12):
        return None

    try:
        pub_dt = parsedate_to_datetime(pub_date_str)
        pub_year = pub_dt.year
        pub_month = pub_dt.month
    except Exception:
        return None

    # 11〜12月に発行された1〜3月号は翌年扱い
    if pub_month >= 10 and target_month <= 3:
        return (pub_year + 1, target_month)
    # 1〜2月に発行された12月号は前年扱い
    if pub_month <= 2 and target_month == 12:
        return (pub_year - 1, target_month)
    return (pub_year, target_month)


def _month_overlaps_window(year: int, month: int, window_start: date, window_end: date) -> bool:
    first_day = date(year, month, 1)
    last_day = date(year, month, calendar.monthrange(year, month)[1])
    return not (last_day < window_start or first_day > window_end)


def _fetch_kosodate_hiroba_monthly_newsletters(
    window_start: date,
    window_end: date,
    delay_seconds: float = 0.2,
) -> dict[tuple[int, int], tuple[str, list[KosodateHirobaEventDetail], str]]:
    """NEWS RSS (`/feed/`) から対象月レンジに該当する『親子元気ルームだより』PDF を取得・解析する"""
    result: dict[tuple[int, int], tuple[str, list[KosodateHirobaEventDetail], str]] = {}
    try:
        xml_text = _http_get_text(KOSODATE_HIROBA_NEWS_FEED_URL)
        root = ET.fromstring(xml_text)
    except Exception:
        return result

    channel = root.find("channel")
    if channel is None:
        return result

    content_ns = "{http://purl.org/rss/1.0/modules/content/}encoded"
    fetched_count = 0

    for item in channel.findall("item"):
        title = (item.findtext("title") or "").strip()
        if "親子元気ルームだより" not in title and "おたより" not in title:
            continue
        news_link = (item.findtext("link") or "").strip()
        pub_date = (item.findtext("pubDate") or "").strip()
        encoded_html = item.findtext(content_ns) or item.findtext("description") or ""

        m_pdf_url = re.search(r'https?://[^\s"\'<>]+\.pdf', encoded_html, re.I)
        if not m_pdf_url:
            continue

        prelim_ym = _infer_newsletter_year_month(title, pub_date)
        if prelim_ym is None or not _month_overlaps_window(prelim_ym[0], prelim_ym[1], window_start, window_end):
            continue
        if prelim_ym in result:
            continue

        if fetched_count > 0 and delay_seconds > 0:
            time.sleep(delay_seconds)
        try:
            pdf_bytes = _http_get_bytes(m_pdf_url.group(0))
            pdf_text = extract_pdf_text(pdf_bytes)
            ym = _infer_newsletter_year_month(title, pub_date, pdf_text) or prelim_ym
            room_target_age, details = parse_kosodate_hiroba_newsletter_text(
                pdf_text=pdf_text,
                source_news_url=news_link or None,
            )
            result[ym] = (room_target_age, details, news_link)
            fetched_count += 1
        except Exception:
            continue

    return result


def _match_hiroba_detail(
    title: str,
    ev_date: date,
    details: list[KosodateHirobaEventDetail],
) -> Optional[KosodateHirobaEventDetail]:
    """RSS イベントのタイトル・開催日から、おたより PDF の該当イベント詳細を照合する"""
    norm_title = unicodedata.normalize("NFKC", title).strip()
    # 1. タイトル一致を優先
    for d in details:
        if d.title_key and (d.title_key in norm_title or norm_title in d.title_key):
            return d
    # 2. 月日一致でフォールバック（新規講座・単発イベント対応）
    for d in details:
        if d.month_day == (ev_date.month, ev_date.day):
            return d
    return None


def _build_kosodate_hiroba_summary(detail: KosodateHirobaEventDetail) -> str:
    """おたより PDF から抽出したイベント詳細を読みやすい概要文へ整形する"""
    parts: list[str] = []
    if detail.description:
        parts.append(_truncate_text(detail.description, max_chars=260))

    meta_lines: list[str] = []
    if detail.time_text:
        meta_lines.append(f"時間: {detail.time_text}")
    if detail.staff_text:
        meta_lines.append(detail.staff_text)
    if detail.capacity_text:
        meta_lines.append(f"定員: {detail.capacity_text}")
    if detail.reservation_note:
        meta_lines.append(f"申込: {_truncate_text(detail.reservation_note, max_chars=100)}")
    if detail.schedule_note:
        meta_lines.append(f"開催: {detail.schedule_note}")

    if meta_lines:
        parts.append("\n".join(meta_lines))
    return "\n\n".join(parts)


def collect_kosodate_hiroba_rss(
    window_start: date,
    window_end: date,
    fetch_newsletter_pdfs: bool = True,
    max_feed_pages: int = 4,
    detail_delay_seconds: float = 0.2,
) -> list[RawEventRecord]:
    """
    2. 前橋市子育てひろば（元気21）公式イベント RSS フィード（複数ページ巡回）
       ＋ 月刊『親子元気ルームだより』PDF から詳細（開催時刻・概要・定員・予約要否）を補完収集
    """
    content_ns = "{http://purl.org/rss/1.0/modules/content/}encoded"
    facility = resolve_facility("前橋市子育てひろば", hint_id="genki21_hiroba")

    newsletters = (
        _fetch_kosodate_hiroba_monthly_newsletters(
            window_start=window_start,
            window_end=window_end,
            delay_seconds=detail_delay_seconds,
        )
        if fetch_newsletter_pdfs
        else {}
    )

    seen_links: set[str] = set()
    records: list[RawEventRecord] = []

    for page in range(1, max_feed_pages + 1):
        feed_url = KOSODATE_HIROBA_FEED_URL if page == 1 else f"{KOSODATE_HIROBA_FEED_URL}?paged={page}"
        try:
            xml_text = _http_get_text(feed_url)
            root = ET.fromstring(xml_text)
        except urllib.error.HTTPError as exc:
            if exc.code == 404 and page > 1:
                break
            if page == 1:
                raise
            break
        except Exception:
            if page == 1:
                raise
            break

        channel = root.find("channel")
        if channel is None:
            break
        items = channel.findall("item")
        if not items:
            break

        page_dates: list[date] = []
        for item in items:
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            if not title or not link or link in seen_links:
                continue
            seen_links.add(link)

            encoded_html = item.findtext(content_ns) or item.findtext("description") or ""
            plain_text = _strip_html(encoded_html)
            ev_date = _parse_jp_date(plain_text)
            if ev_date is None:
                continue
            page_dates.append(ev_date)

            if any(k in title for k in NON_EVENT_TITLES):
                continue
            if not (window_start <= ev_date <= window_end):
                continue

            start_time, end_time = extract_time_range(plain_text)
            if "All Day" in plain_text and start_time is None:
                start_time, end_time = None, None

            # 不要な Sugar Calendar ラベル（Date: / Time: / All Day）を除いた概要文を生成
            summary_lines = []
            for line in plain_text.splitlines():
                if re.match(r"^(Date|Time)\s*:?$", line, re.I):
                    continue
                if re.match(r"^\d{4}年\d{1,2}月\d{1,2}日$", line):
                    continue
                if line in ("All Day",):
                    continue
                summary_lines.append(line)
            summary = _scrub_pii(" ".join(summary_lines).strip())
            requires_reservation: Optional[bool] = None
            target_age = "0歳〜2歳と保護者（親子元気ルーム）"
            source_url = link

            # 該当月のおたより PDF から開催時刻・詳細・予約要否を補完
            monthly_bundle = newsletters.get((ev_date.year, ev_date.month))
            if monthly_bundle is not None:
                room_target_age, month_details, news_link = monthly_bundle
                target_age = room_target_age
                matched = _match_hiroba_detail(title, ev_date, month_details)
                if matched is not None:
                    start_time = matched.start_time or start_time
                    end_time = matched.end_time or end_time
                    enriched_summary = _build_kosodate_hiroba_summary(matched)
                    if enriched_summary:
                        summary = enriched_summary
                    if matched.requires_reservation is not None:
                        requires_reservation = matched.requires_reservation
                    if news_link:
                        source_url = news_link

            if not summary:
                summary = f"前橋市子育てひろば（前橋プラザ元気21 2階）で開催される「{title}」です。詳細は公式ページをご確認ください。"

            records.append(
                RawEventRecord(
                    source_type=SourceType.MAEBASHI_CITY_HP,
                    source_url=source_url,
                    raw_title=title,
                    event_date=ev_date,
                    raw_venue_name=facility.official_name if facility else "前橋市子育てひろば",
                    raw_start_time=start_time,
                    raw_end_time=end_time,
                    raw_description=summary,
                    raw_target_age=target_age,
                    raw_categories=["子育てひろば"],
                    requires_reservation=requires_reservation,
                    address=facility.address if facility else "前橋市本町二丁目12番1号 前橋プラザ元気21 2階",
                    facility_hint_id=facility.id if facility else "genki21_hiroba",
                )
            )

        # このページ内の全イベントが window_start より前なら以降のページは不要
        if page_dates and max(page_dates) < window_start:
            break

    return records


@dataclass
class IgooEventDetail:
    """まえばし igoo の個別イベント詳細ページ (`<table class="evst">`) から抽出した詳細情報"""
    time_text: str = ""
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    venue_text: str = ""
    fee_text: str = ""
    registration_text: str = ""
    requires_reservation: Optional[bool] = None
    target_age_text: str = ""
    content_text: str = ""
    organizer_text: str = ""
    official_url: Optional[str] = None
    instagram_urls: list[str] = field(default_factory=list)


class _IgooDetailTableParser(HTMLParser):
    """igoo 個別イベントページの `<table class="evst">` から `<th>` / `<td>` ペアを抽出するパーサー"""

    def __init__(self) -> None:
        super().__init__()
        self._table_depth = 0
        self._in_evst = False
        self._in_tr = False
        self._current_cell: Optional[str] = None  # "th" | "td"
        self._th_parts: list[str] = []
        self._td_parts: list[str] = []
        self._td_links: list[str] = []
        self.rows: list[tuple[str, str, list[str]]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        attr_map = dict(attrs)
        if tag == "table":
            classes = (attr_map.get("class") or "").split()
            if "evst" in classes and not self._in_evst:
                self._in_evst = True
                self._table_depth = 1
            elif self._in_evst:
                self._table_depth += 1
            return

        if not self._in_evst:
            return

        if tag == "tr":
            self._in_tr = True
            self._th_parts = []
            self._td_parts = []
            self._td_links = []
        elif tag in ("th", "td") and self._in_tr:
            self._current_cell = tag
        elif tag == "br" and self._current_cell == "td":
            self._td_parts.append("\n")
        elif tag == "a" and self._current_cell == "td":
            href = (attr_map.get("href") or "").strip()
            if href.startswith(("http://", "https://")):
                self._td_links.append(href)

    def handle_endtag(self, tag: str) -> None:
        if tag == "table" and self._in_evst:
            self._table_depth -= 1
            if self._table_depth <= 0:
                self._in_evst = False
                self._table_depth = 0
            return

        if not self._in_evst:
            return

        if tag in ("p", "div", "li") and self._current_cell == "td":
            self._td_parts.append("\n")
        elif tag == self._current_cell:
            self._current_cell = None
        elif tag == "tr" and self._in_tr:
            raw_th = unescape("".join(self._th_parts))
            norm_th = re.sub(r"[\s　]+", "", unicodedata.normalize("NFKC", raw_th))
            raw_td = unescape("".join(self._td_parts))
            td_lines = [" ".join(line.split()) for line in raw_td.splitlines()]
            clean_td = "\n".join(line for line in td_lines if line).strip()
            if norm_th:
                self.rows.append((norm_th, clean_td, list(self._td_links)))
            self._in_tr = False

    def handle_data(self, data: str) -> None:
        if not self._in_evst or not self._current_cell:
            return
        if self._current_cell == "th":
            self._th_parts.append(data)
        elif self._current_cell == "td":
            self._td_parts.append(data)


def _scrub_pii(text: str) -> str:
    """公開データに個人のメールアドレスや電話番号が混入しないよう除去・整形する"""
    if not text:
        return ""
    # メールアドレスを除去（直前の「Eメール:」等のラベルだけ残る場合も整理）
    cleaned = re.sub(
        r"(?:[・\-]\s*)?(?:Eメール|メール|Mail|Email)\s*[：:]\s*[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
        "",
        text,
        flags=re.I,
    )
    cleaned = re.sub(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "", cleaned)
    # 電話番号を除去（「電話(027-xxx-xxxx)」の空括弧残骸も合わせて除去）
    cleaned = re.sub(
        r"(?:[・\-]\s*)?(?:TEL|電話|☎)\s*[：:]?\s*[（(]?\s*0\d{1,4}[-−－(]\d{1,4}[-−－)]\d{3,4}\s*[）)]?",
        "",
        cleaned,
        flags=re.I,
    )
    cleaned = re.sub(r"[（(]\s*0\d{1,4}[-−－]\d{1,4}[-−－]\d{3,4}\s*[）)]", "", cleaned)
    cleaned = re.sub(r"\b0\d{1,4}[-−－]\d{1,4}[-−－]\d{3,4}\b", "", cleaned)
    lines = []
    for line in cleaned.splitlines():
        s = " ".join(line.split()).strip()
        if not s or s in ("・", "-"):
            continue
        lines.append(s)
    return "\n".join(lines).strip()


def _truncate_text(text: str, max_chars: int = 320) -> str:
    """概要文を指定文字数で打ち切る（全文と誤認されないよう区切り探索せず max_chars で切り、末尾に '…' を付与する）"""
    if len(text) <= max_chars:
        return text
    return text[:max_chars].rstrip().rstrip("…") + "…"


def _infer_igoo_reservation(registration_text: str) -> Optional[bool]:
    """igoo 詳細ページの「申込・受付方法」テキストから予約要否を判定する"""
    if not registration_text:
        return None
    norm = unicodedata.normalize("NFKC", registration_text)
    has_required = any(
        k in norm
        for k in (
            "要予約",
            "要申込",
            "要申込み",
            "事前予約",
            "事前申込",
            "事前申込み",
            "予約制",
            "申込フォーム",
            "申込みフォーム",
            "応募フォーム",
            "お申し込みください",
            "お申込みください",
            "申込期限",
            "申込み期限",
            "先着",
            "抽選",
            "電話予約",
            "メールで申込",
            "メールにて申込",
        )
    )
    has_not_required = any(
        k in norm
        for k in ("なし", "不要", "予約不要", "申込不要", "申込み不要", "自由参加", "出入り自由", "当日直接", "会場へお越しください", "直接会場")
    )
    if has_required and not has_not_required:
        return True
    if has_not_required and not has_required:
        return False
    return None


def _is_multi_slot_time_text(time_text: str, start_time: Optional[str], end_time: Optional[str]) -> bool:
    """単純な『12:00〜17:00』以外に複数の時間帯や補足注記が含まれているかを判定する"""
    if not time_text:
        return False
    if "\n" in time_text:
        return True
    norm = unicodedata.normalize("NFKC", time_text).strip()
    # 単一範囲（例: 12:00~17:00, 10時から16時）のみなら日時欄と重複するため不要
    if start_time and re.fullmatch(
        r"(?:午前|午後)?\s*\d{1,2}(?::\d{2}|時(?:\d{1,2}分|半)?)\s*(?:[~～〜\-－ー]|から)\s*(?:(?:午前|午後)?\s*\d{1,2}(?::\d{2}|時(?:\d{1,2}分|半)?))?(?:頃|ころ|予定|まで)?",
        norm,
    ):
        return False
    return len(norm) >= 12


def parse_igoo_event_detail_html(html: str) -> IgooEventDetail:
    """まえばし igoo の個別イベント詳細ページ HTML から時間・内容・料金・申込方法等を抽出する"""
    parser = _IgooDetailTableParser()
    parser.feed(html)

    detail = IgooEventDetail()
    ig_candidates: list[str] = []
    for label, value, links in parser.rows:
        if not value and not links:
            continue
        # イベント詳細表内の Instagram リンクを収集（ヘッダ/フッタの igoo_maebashi は自然に除外される）
        for href in links:
            if "instagram.com" in href.lower():
                ig_candidates.append(href)
        for ig_u in extract_instagram_urls_from_html(value):
            ig_candidates.append(ig_u)
        # 「お問合せ先」は個人のメールアドレスや電話番号が含まれるため意図的に除外する
        if any(k in label for k in ("問合せ", "問い合わせ", "連絡先")):
            continue
        if label in ("時間", "開催時間"):
            detail.time_text = value
            st, et = extract_time_range(value)
            detail.start_time = st
            detail.end_time = et
        elif label in ("会場", "場所") and not detail.venue_text:
            detail.venue_text = value
        elif label in ("料金", "参加費", "入場料"):
            detail.fee_text = _scrub_pii(value)
        elif any(k in label for k in ("申込", "受付方法", "予約")):
            detail.registration_text = _scrub_pii(value)
            detail.requires_reservation = _infer_igoo_reservation(detail.registration_text)
        elif label in ("対象", "対象年齢", "対象者"):
            detail.target_age_text = value
        elif label in ("内容", "イベント内容", "概要"):
            detail.content_text = _scrub_pii(value)
        elif label == "主催":
            detail.organizer_text = value
        elif label in ("URL", "公式URL", "ホームページ", "HP"):
            for href in links:
                if "igoo.info" not in href:
                    detail.official_url = href
                    break

    # igoo 詳細ページでは `<table class="evst">` 外の `<a class="sharebutton">` 等に
    # 主催者 Instagram が掲載されるため、ページ全体から抽出（ポータル公式 `igoo_maebashi` は除外済み）
    ig_candidates.extend(extract_instagram_urls_from_html(html))
    detail.instagram_urls = _build_related_links(primary_url="", extracted_instagram_urls=ig_candidates)
    return detail


def _build_igoo_summary(
    detail: Optional[IgooEventDetail],
    categories: list[str],
    raw_venue: str,
) -> str:
    """igoo 詳細ページから抽出した内容・料金・申込方法をもとに、読みやすい概要文を組み立てる"""
    if detail and (detail.content_text or detail.fee_text or detail.registration_text):
        parts: list[str] = []
        if detail.content_text:
            parts.append(_truncate_text(detail.content_text, max_chars=800))
        meta_lines: list[str] = []
        if detail.time_text and _is_multi_slot_time_text(
            detail.time_text, detail.start_time, detail.end_time
        ):
            compact_time = " / ".join(line.strip() for line in detail.time_text.splitlines() if line.strip())
            meta_lines.append(f"時間: {_truncate_text(compact_time, max_chars=200)}")
        if detail.fee_text:
            compact_fee = " ".join(detail.fee_text.split())
            meta_lines.append(f"料金: {_truncate_text(compact_fee, max_chars=250)}")
        if detail.registration_text:
            compact_reg = " ".join(detail.registration_text.split())
            meta_lines.append(f"申込・受付: {_truncate_text(compact_reg, max_chars=300)}")
        if meta_lines:
            parts.append("\n".join(meta_lines))
        return "\n\n".join(parts)

    summary_parts = []
    if categories:
        summary_parts.append(f"カテゴリ: {'・'.join(categories)}")
    if raw_venue:
        summary_parts.append(f"会場: {raw_venue}")
    summary_parts.append("詳細はまえばし igoo のイベントページをご確認ください。")
    return " / ".join(summary_parts)


def collect_igoo_fullcal_json(
    window_start: date,
    window_end: date,
    fetch_details: bool = True,
    detail_delay_seconds: float = 0.2,
) -> list[RawEventRecord]:
    """3. まえばし igoo の Event Organiser FullCalendar AJAX JSON + 詳細ページから子育て・親子向けイベントを収集"""
    # FullCalendar の end は排他的 ([start, end)) のため、window_end 当日のイベントを取りこぼさないよう +1 日して問い合わせる
    query = urllib.parse.urlencode(
        {
            "action": "eventorganiser-fullcal",
            "start": window_start.isoformat(),
            "end": (window_end + timedelta(days=1)).isoformat(),
        }
    )
    url = f"{IGOO_FULLCAL_BASE_URL}?{query}"
    raw_text = _http_get_text(url)
    items = json.loads(raw_text)
    if not isinstance(items, list):
        return []

    detail_cache: dict[str, Optional[IgooEventDetail]] = {}
    records: list[RawEventRecord] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        title = unescape(str(item.get("title") or "")).strip()
        event_url = str(item.get("url") or "").strip()
        start_raw = str(item.get("start") or "").strip()
        end_raw = str(item.get("end") or "").strip()
        desc_html = str(item.get("description") or "")

        if not title or not event_url or not start_raw:
            continue
        if any(k in title for k in NON_EVENT_TITLES):
            continue

        # `<div class="cat-text"><p>聴く</p>...</div>` から igoo 標準カテゴリを抽出
        categories = [
            unescape(c).strip()
            for c in re.findall(r"<p>([^<]+)</p>", desc_html)
            if c.strip()
        ]
        # `<div class="venue-text">会場名</div>` から会場を抽出
        m_venue = re.search(r'class=["\']venue-text["\'][^>]*>(.*?)</div>', desc_html, re.S)
        raw_venue = _strip_html(m_venue.group(1)) if m_venue else ""
        raw_venue = re.sub(r"^(会場|集合場所|場所)\s*[：:]\s*", "", raw_venue).strip()
        if not raw_venue:
            raw_venue = "前橋まちなか"

        plain_desc = _strip_html(desc_html)

        # 大人向け飲酒・婚活・ビジネスイベントを除外し、子ども・親子・ファミリー向けを通す
        if not is_child_friendly_event(title=title, description=plain_desc, categories=categories):
            continue

        start_date = _parse_iso_date(start_raw)
        end_date = _parse_iso_date(end_raw) if end_raw else start_date
        if not start_date:
            continue
        if end_date is None:
            end_date = start_date

        all_day = bool(item.get("allDay", False))
        # FullCalendar の終日イベントは end が翌日 00:00 になる仕様を補正
        if all_day and end_date > start_date and "T00:00:00" in end_raw:
            end_date = end_date - timedelta(days=1)

        expanded_dates = _expand_date_span(start_date, end_date, window_start, window_end)
        if not expanded_dates:
            continue

        # 個別イベント詳細ページから時間・内容・料金・申込方法を取得（同一URLはキャッシュ）
        detail: Optional[IgooEventDetail] = None
        if fetch_details:
            if event_url not in detail_cache:
                if detail_cache and detail_delay_seconds > 0:
                    time.sleep(detail_delay_seconds)
                try:
                    detail_html = _http_get_text(event_url)
                    detail_cache[event_url] = parse_igoo_event_detail_html(detail_html)
                except Exception:
                    detail_cache[event_url] = None
            detail = detail_cache[event_url]

        # 詳細ページに大人向け限定ワードが含まれる場合も再フィルタする
        if detail and detail.content_text:
            if not is_child_friendly_event(
                title=title,
                description=f"{plain_desc} {detail.content_text}",
                categories=categories,
            ):
                continue

        cal_start_time = None if all_day else _extract_iso_time(start_raw)
        cal_end_time = None if all_day else _extract_iso_time(end_raw)
        start_time = (detail.start_time if detail and detail.start_time else None) or cal_start_time
        end_time = (detail.end_time if detail and detail.end_time else None) or cal_end_time

        venue_candidate = raw_venue
        if (not venue_candidate or venue_candidate == "前橋まちなか") and detail and detail.venue_text:
            venue_candidate = detail.venue_text.splitlines()[0].strip()

        facility = resolve_facility(venue_candidate)
        venue_name = facility.official_name if facility else venue_candidate
        address = facility.address if (facility and facility.address) else None

        summary = _build_igoo_summary(detail, categories, venue_candidate)
        requires_reservation = detail.requires_reservation if detail else None
        raw_target_age = detail.target_age_text if detail and detail.target_age_text else ""

        sub_links = _build_related_links(
            primary_url=event_url,
            extracted_instagram_urls=detail.instagram_urls if detail else None,
            facility=facility,
        )

        for ev_date in expanded_dates:
            records.append(
                RawEventRecord(
                    source_type=SourceType.IGOO,
                    source_url=event_url,
                    raw_title=title,
                    event_date=ev_date,
                    raw_venue_name=venue_name,
                    raw_start_time=start_time,
                    raw_end_time=end_time,
                    raw_description=summary,
                    raw_target_age=raw_target_age,
                    raw_categories=categories,
                    requires_reservation=requires_reservation,
                    address=address,
                    facility_hint_id=facility.id if facility else None,
                    sub_source_urls=list(sub_links),
                )
            )

    return records


@dataclass
class ShakyoSalonRow:
    """前橋市社会福祉協議会『子育てサロン一覧表』PDF の1行データ"""
    no: str = ""
    area: str = ""
    salon_name: str = ""
    venue_name: str = ""
    schedule_rule: str = ""
    time_text: str = ""
    target_age: str = ""
    organizer: str = ""


def _clean_pdf_cell_text(text: str) -> str:
    """PDF セル内の半角カナ・全角スペース・カタカナ直後のハイフン誤表記等を読みやすく整形する"""
    if not text:
        return ""
    norm = unicodedata.normalize("NFKC", text)
    norm = re.sub(r"([ァ-ヶ])-", r"\1ー", norm)
    norm = norm.replace("‘", "'").replace("’", "'")
    return " ".join(norm.split()).strip()


def find_shakyo_salon_pdf_url(html: str, base_url: str = SHAKYO_KOSODATE_SALON_PAGE_URL) -> Optional[str]:
    """前橋市社協『子育てサロン』ページ HTML から最新の『子育てサロン一覧表』PDF URL を抽出する"""
    pdf_candidates: list[tuple[str, str]] = []
    for href, raw_label in re.findall(r'<a[^>]+href=["\']([^"\']+\.pdf[^"\']*)["\'][^>]*>(.*?)</a>', html, re.S | re.I):
        abs_url = urllib.parse.urljoin(base_url, unescape(href).strip())
        label = _strip_html(raw_label)
        pdf_candidates.append((label, abs_url))

    for label, url in pdf_candidates:
        if "子育てサロン" in label or "一覧" in label:
            return url
    return pdf_candidates[0][1] if pdf_candidates else None


def parse_shakyo_salon_pdf_rows(pdf_bytes: bytes) -> list[ShakyoSalonRow]:
    """
    前橋市社会福祉協議会『子育てサロン一覧表』PDF から座標付きスパンを抽出し、
    ヘッダ列（No / 地区 / サロン名 / 実施場所 / 実施固定日 / 実施時間 / 対象者 / 主体名）の
    X座標を基準に各行を構造化する（空セルがあっても列ズレしない）。
    """
    header_key_map = {
        "No": "no",
        "地区": "area",
        "サロン名": "salon_name",
        "実施場所": "venue_name",
        "実施固定日": "schedule_rule",
        "実施時間": "time_text",
        "対象者": "target_age",
        "主体名": "organizer",
    }

    rows: list[ShakyoSalonRow] = []
    for page_spans in extract_pdf_positioned_spans(pdf_bytes):
        if not page_spans:
            continue

        # 1. Y座標ごとにグループ化（上位＝Y大から降順）
        y_groups: list[tuple[float, list[tuple[float, str]]]] = []
        for x, y, text in page_spans:
            placed = False
            for idx, (gy, items) in enumerate(y_groups):
                if abs(y - gy) <= 4.0:
                    items.append((x, text))
                    placed = True
                    break
            if not placed:
                y_groups.append((y, [(x, text)]))
        y_groups.sort(key=lambda g: g[0], reverse=True)

        # 2. ヘッダ行を検出して各列の X 開始座標を確定
        col_defs: list[tuple[float, str]] = []
        header_y: Optional[float] = None
        for gy, items in y_groups:
            matched_cols: list[tuple[float, str]] = []
            for x, text in sorted(items, key=lambda t: t[0]):
                norm_hdr = re.sub(r"[\s　]+", "", unicodedata.normalize("NFKC", text))
                if norm_hdr in header_key_map:
                    matched_cols.append((x, header_key_map[norm_hdr]))
            if len(matched_cols) >= 5:
                col_defs = sorted(matched_cols, key=lambda c: c[0])
                header_y = gy
                break

        if not col_defs or header_y is None:
            continue

        # 3. ヘッダより下の各行を列X座標へマッピング
        for gy, items in y_groups:
            if gy >= header_y - 2.0:
                continue
            cell_map: dict[str, list[str]] = {field_name: [] for _, field_name in col_defs}
            for x, text in sorted(items, key=lambda t: t[0]):
                # 左揃え列（idx >= 1）はヘッダXの -3pt 以降で一致、それ未満は先頭列 (No)
                assigned = col_defs[0][1]
                for col_x, field_name in col_defs[1:]:
                    if x >= col_x - 3.0:
                        assigned = field_name
                    else:
                        break
                cell_map[assigned].append(text)

            row = ShakyoSalonRow(
                no=_clean_pdf_cell_text("".join(cell_map.get("no", []))),
                area=_clean_pdf_cell_text("".join(cell_map.get("area", []))),
                salon_name=_clean_pdf_cell_text("".join(cell_map.get("salon_name", []))),
                venue_name=_clean_pdf_cell_text("".join(cell_map.get("venue_name", []))),
                schedule_rule=_clean_pdf_cell_text("".join(cell_map.get("schedule_rule", []))),
                time_text=_clean_pdf_cell_text("".join(cell_map.get("time_text", []))),
                target_age=_clean_pdf_cell_text("".join(cell_map.get("target_age", []))),
                organizer=_clean_pdf_cell_text("".join(cell_map.get("organizer", []))),
            )
            if row.salon_name:
                rows.append(row)

    return rows


def _is_new_year_closure(d: date) -> bool:
    """公共施設・公民館が休館となる年末年始期間（12/29〜1/3）を判定する"""
    return (d.month == 12 and d.day >= 29) or (d.month == 1 and d.day <= 3)


def _format_shakyo_salon_title(row: ShakyoSalonRow) -> str:
    """カレンダー上で内容がすぐ伝わるよう、必要に応じて地区・子育てサロン表記を補完する"""
    name = row.salon_name.strip()
    if name == "子育てひろば":
        return f"【{row.area}地区】{name}" if row.area else name
    if any(k in name for k in ("子育て", "サロン", "サークル")):
        return name
    if row.area:
        return f"【{row.area}地区】子育てサロン「{name}」"
    return f"子育てサロン「{name}」"


def _iter_year_months(window_start: date, window_end: date) -> list[tuple[int, int]]:
    months: list[tuple[int, int]] = []
    y, m = window_start.year, window_start.month
    while (y, m) <= (window_end.year, window_end.month):
        months.append((y, m))
        if m == 12:
            y += 1
            m = 1
        else:
            m += 1
    return months


def collect_shakyo_kosodate_salon_pdf(
    window_start: date,
    window_end: date,
) -> list[RawEventRecord]:
    """
    4. 前橋市社会福祉協議会『子育てサロン』公式ページから最新の『子育てサロン一覧表』PDF を取得し、
    定期開催固定日（第N曜日・最終曜日・毎週曜日）を対象ウィンドウ内の開催日へ展開する。
    """
    page_html = _http_get_text(SHAKYO_KOSODATE_SALON_PAGE_URL)
    pdf_url = find_shakyo_salon_pdf_url(page_html, base_url=SHAKYO_KOSODATE_SALON_PAGE_URL)
    if not pdf_url:
        return []

    pdf_bytes = _http_get_bytes(pdf_url)
    salon_rows = parse_shakyo_salon_pdf_rows(pdf_bytes)
    if not salon_rows:
        return []

    year_months = _iter_year_months(window_start, window_end)
    records: list[RawEventRecord] = []

    for row in salon_rows:
        # 会場や開催固定日が空欄、または不定期（「土日祝」等）のサロンは誤予定を防ぐためスキップ
        if not row.venue_name or not row.schedule_rule:
            continue
        rule_combined = f"{row.schedule_rule} {row.time_text}".strip()

        expanded: list[tuple[date, Optional[str], Optional[str]]] = []
        for yr, mo in year_months:
            for ev_date, st, et in expand_schedule_rule(rule_combined, yr, mo):
                if window_start <= ev_date <= window_end and not _is_new_year_closure(ev_date):
                    expanded.append((ev_date, st, et))

        if not expanded:
            continue

        # 複数会場併記（「・」「、」）や細かな室名付きの場合は元の表記を残しつつ住所・施設IDのみ補完
        is_multi_venue = ("・" in row.venue_name) or ("、" in row.venue_name) or ("他" in row.venue_name)
        facility = resolve_facility(row.venue_name)
        venue_name = row.venue_name if (is_multi_venue or facility is None) else facility.official_name
        address = facility.address if (facility and facility.address and not is_multi_venue) else None
        facility_hint_id = facility.id if (facility and not is_multi_venue) else None

        title = _format_shakyo_salon_title(row)
        schedule_display = f"{row.schedule_rule} {row.time_text}".strip()
        summary_lines = [
            f"{row.area}地区の子育てサロンです。" if row.area else "地域の子育てサロンです。",
            "",
            f"開催目安: {schedule_display}",
        ]
        if is_multi_venue:
            summary_lines.append(f"実施場所: {row.venue_name}")
        if row.organizer:
            summary_lines.append(f"主体: {_scrub_pii(row.organizer)}")
        summary_lines.append(
            "※定期開催予定のため、祝日・年末年始・天候等により変更または休止となる場合があります。最新の開催状況は主催者のSNS・公式サイトや地域の公民館報等でご確認ください。"
        )
        description = "\n".join(summary_lines)

        categories = ["子育てサロン"]
        if row.area:
            categories.append(f"{row.area}地区")

        salon_extra_urls = list(SHAKYO_SALON_RELATED_LINKS.get(row.salon_name.strip(), ()))
        sub_links = _build_related_links(
            primary_url=SHAKYO_KOSODATE_SALON_PAGE_URL,
            facility=facility if not is_multi_venue else None,
            extra_related_urls=salon_extra_urls,
        )

        for ev_date, st, et in expanded:
            records.append(
                RawEventRecord(
                    source_type=SourceType.MAEBASHI_SHAKYO,
                    source_url=SHAKYO_KOSODATE_SALON_PAGE_URL,
                    raw_title=title,
                    event_date=ev_date,
                    raw_venue_name=venue_name,
                    raw_start_time=st,
                    raw_end_time=et,
                    raw_description=description,
                    raw_target_age=row.target_age,
                    raw_categories=categories,
                    requires_reservation=None,
                    address=address,
                    facility_hint_id=facility_hint_id,
                    sub_source_urls=list(sub_links),
                )
            )

    return records


@dataclass
class ShakyoKodomoShokudoEntry:
    anchor: str
    name: str
    schedule_text: str
    location_text: str
    activity_text: str
    external_urls: list[str] = field(default_factory=list)


_SHAKYO_SHOKUDO_TRACKING_PARAMS: frozenset[str] = frozenset({
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_content",
    "utm_term",
    "fbclid",
    "igshid",
    "igsh",
    "stkn",
    "ref_src",
    "hl",
    "oat_content",
})


def _clean_shokudo_external_url(raw_href: str) -> Optional[str]:
    """こども食堂ページ内の主催者リンク・案内PDFリンクを正規化し、トラッキングパラメータやサイト内ナビを除外する"""
    href = unescape(raw_href or "").strip()
    if not href or href.startswith("#") or href.lower().startswith(("mailto:", "tel:", "javascript:")):
        return None

    full = urllib.parse.urljoin(SHAKYO_KODOMO_SHOKUDO_PAGE_URL, href)
    parsed = urllib.parse.urlsplit(full)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None

    host = parsed.netloc.lower()
    path_lower = parsed.path.lower()
    # 社協サイト内の一般ナビリンク（PDFチラシ以外）は関連リンクから除外
    if "mae-shakyo.or.jp" in host and not path_lower.endswith(".pdf"):
        return None

    # トラッキング系クエリパラメータを除去
    if parsed.query:
        kept_params = [
            (k, v)
            for k, v in urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
            if k.lower() not in _SHAKYO_SHOKUDO_TRACKING_PARAMS
        ]
        new_query = urllib.parse.urlencode(kept_params)
    else:
        new_query = ""

    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, parsed.path, new_query, parsed.fragment))


def parse_shakyo_kodomo_shokudo_html(html_text: str) -> list[ShakyoKodomoShokudoEntry]:
    """
    前橋市社会福祉協議会「こどもの居場所一覧（こども食堂）」HTML を解析し、各団体の構造化エントリを返す。
    ※PII保護のため「申込・連絡先」「お問合せ先」の本文（個人名・電話番号・メールアドレス）は抽出しない。
    """
    # フッター・サイドバーを切り落とす
    body = re.split(r"<!--\s*/#main\s*-->|<footer\b|<aside\b|<div[^>]+id=[\"'](?:sub|side|footer)[\"']", html_text, maxsplit=1, flags=re.I)[0]
    parts = re.split(r"(?=<h2\b)", body, flags=re.I)

    entries: list[ShakyoKodomoShokudoEntry] = []
    for sec in parts[1:]:
        m_h2 = re.match(r"<h2[^>]*>(.*?)</h2>", sec, flags=re.S | re.I)
        if not m_h2:
            continue
        title = " ".join(re.sub(r"<[^>]+>", "", unescape(m_h2.group(1))).split())
        if not title or title in ("こどもの居場所一覧", "メニュー", "子どものこと"):
            continue
        m_id = re.search(r'\bid=["\']([^"\']+)["\']', m_h2.group(0), flags=re.I)
        anchor = m_id.group(1).strip() if m_id else ""

        rest = sec[m_h2.end():]
        subs = re.split(r"(?=<h3\b)", rest, flags=re.I)
        schedule_text = ""
        location_text = ""
        activity_text = ""
        external_urls: list[str] = []

        for sub in subs[1:]:
            m_h3 = re.match(r"<h3[^>]*>(.*?)</h3>(.*)", sub, flags=re.S | re.I)
            if not m_h3:
                continue
            heading = " ".join(re.sub(r"<[^>]+>", "", unescape(m_h3.group(1))).split())
            sub_html = m_h3.group(2)

            # 公開リンク（主催者SNS・HP・チラシPDF）はセクション内 <a> から収集
            for raw_href in re.findall(r'<a[^>]+href=["\']([^"\']+)["\']', sub_html, flags=re.I):
                cleaned_url = _clean_shokudo_external_url(raw_href)
                if cleaned_url and cleaned_url not in external_urls:
                    external_urls.append(cleaned_url)

            # PIIを含む「申込・連絡先」「お問合せ先」の本文テキストは絶対に読み込まない
            if any(k in heading for k in ("連絡先", "問合せ", "問い合せ", "申込")):
                continue

            v = re.sub(r"<br\s*/?>", "\n", sub_html, flags=re.I)
            v = re.sub(r"</(?:p|div|li|tr)>", "\n", v, flags=re.I)
            v = re.sub(r"<[^>]+>", "", unescape(v))
            lines = [
                " ".join(line.split())
                for line in v.splitlines()
                if line.strip() and "ページの先頭へ" not in line
            ]
            clean_val = "\n".join(lines).strip()

            if "開催日" in heading or "日時" in heading:
                schedule_text = clean_val
            elif "場所" in heading or "会場" in heading:
                location_text = clean_val
            elif "活動内容" in heading or "内容" in heading:
                activity_text = clean_val

        if not schedule_text and not location_text:
            continue

        entries.append(
            ShakyoKodomoShokudoEntry(
                anchor=anchor,
                name=title,
                schedule_text=schedule_text,
                location_text=location_text,
                activity_text=activity_text,
                external_urls=external_urls,
            )
        )

    return entries


def _parse_shokudo_venue_and_address(location_text: str) -> tuple[str, Optional[str], Optional[str]]:
    """
    こども食堂の「場所」テキストから (venue_name, address, facility_hint_id) を抽出する。
    住所のみ記載されている場合は venue_name=住所, address=None とし、詳細表示での重複を避ける。
    """
    raw_lines = [
        unicodedata.normalize("NFKC", line).strip()
        for line in location_text.splitlines()
        if line.strip() and not line.strip().startswith("※")
    ]
    cleaned_lines: list[str] = []
    for line in raw_lines:
        line = re.sub(r"〒\s*\d{3}[-－]\d{4}\s*", "", line)
        line = re.sub(r"^群馬県\s*", "", line)
        line = line.strip()
        if line:
            cleaned_lines.append(line)

    joined = " ".join(cleaned_lines).strip()
    if not joined:
        return "前橋市内", None, None

    venue_name = ""
    address: Optional[str] = None

    # パターン1: 「前橋市〇〇町1-2-3（施設名）」
    m_addr_paren = re.match(r"^(前橋市[^\s（(]+(?:\s+[^\s（(]+)?)\s*[（(]([^）)]+)[）)]$", joined)
    if m_addr_paren:
        address = m_addr_paren.group(1).strip()
        venue_name = m_addr_paren.group(2).strip()
    else:
        # パターン2: 「施設名（前橋市〇〇町1-2-3）」
        m_venue_paren = re.match(r"^(.+?)\s*[（(](前橋市[^）)]+)[）)]$", joined)
        if m_venue_paren:
            venue_name = m_venue_paren.group(1).strip()
            address = m_venue_paren.group(2).strip()
        elif len(cleaned_lines) >= 2 and cleaned_lines[1].startswith("前橋市"):
            # パターン3: 1行目が施設名、2行目が前橋市住所
            venue_name = cleaned_lines[0].strip()
            address = cleaned_lines[1].strip()
        else:
            # パターン4: 「前橋市日吉町2-10-10 前橋キリスト教会」のように住所の後に施設名
            m_addr_then_venue = re.match(r"^(前橋市\S+町\d[\d\-－]*)\s+(.+)$", joined)
            if m_addr_then_venue and not re.match(r"^(?:\d+[-－]?[A-Z]?棟|\d+階|\d+F)", m_addr_then_venue.group(2)):
                address = m_addr_then_venue.group(1).strip()
                venue_name = m_addr_then_venue.group(2).strip()
            else:
                # 住所のみ、または施設名のみ
                venue_name = joined
                address = None

    facility = resolve_facility(venue_name)
    if facility is not None:
        return (
            facility.official_name,
            facility.address or address,
            facility.id,
        )
    return venue_name, address, None


def _infer_shokudo_reservation(schedule_text: str, activity_text: str) -> Optional[bool]:
    combined = unicodedata.normalize("NFKC", f"{schedule_text}\n{activity_text}")
    if any(k in combined for k in ("予約なしでも", "ご予約なし", "予約不要", "申込不要")):
        return False
    if any(k in combined for k in ("要予約", "事前予約", "予約制", "要事前予約")):
        return True
    return None


def _infer_shokudo_target_age(activity_text: str) -> str:
    norm = unicodedata.normalize("NFKC", activity_text)
    if "18歳まで" in norm:
        return "0歳〜18歳（子どもと地域の方）"
    if any(k in norm for k in ("子どもから高齢者まで", "どなたでも", "誰でも")):
        return "子どもから大人まで（どなたでも）"
    return ""


def _clean_shokudo_activity_lines(activity_text: str, entry_name: str) -> list[str]:
    """活動内容テキストから PII とリンク案内のみの行（Instagram↓ 等）を取り除いて整形する"""
    scrubbed = _scrub_pii(activity_text)
    cleaned: list[str] = []
    link_only_pattern = re.compile(
        r"^[・\-☆※↓↑\s]*(?:"
        r".*[（(](?:Instagram|Facebook|Twitter|X|HP|ホームページ|YouTube|公式LINE)[）)]"
        r"|.*(?:Instagram|Facebook|Twitter|ホームページ|HP|公式LINE|YouTube)[：:↓↑\s]*"
        r"|(?:↓|↑)?.*(?:チラシをご覧ください|ご確認ください|周知|ご覧いただけます|チェックしてみてください)"
        r")[!！。↓↑\s]*$",
        flags=re.I,
    )
    norm_entry = re.sub(r"[\s　]+", "", entry_name)
    for raw_line in scrubbed.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if re.sub(r"[\s　]+", "", line) == norm_entry:
            continue
        if link_only_pattern.match(line):
            continue
        cleaned.append(line)
    return cleaned


def _is_fixed_shokudo_schedule(schedule_text: str) -> bool:
    """不定期・曖昧スケジュールを除外し、カレンダー日へ安全に展開できる定期ルールのみ許可する"""
    norm = unicodedata.normalize("NFKC", schedule_text)
    if not norm:
        return False
    # 1行目（メイン開催ルール）を基準に判定
    first_line = norm.splitlines()[0].strip()
    ambiguous_markers = ("不定期", "または", "もしくは", "程度", "次回開催日", "開催されました")
    if any(m in first_line for m in ambiguous_markers):
        return False
    # 「毎月1回 11:00〜14:00」のように曜日・第N・日付の指定がない場合は除外
    if not any(k in first_line for k in ("曜日", "曜", "毎週", "第", "最終")) and not re.search(r"毎月\s*\d{1,2}\s*日", first_line):
        return False
    # 「毎月1回 日曜日」のように第何週か不明なルールを除外
    if re.search(r"毎月\s*1\s*回", first_line) and "第" not in first_line and "最終" not in first_line:
        return False
    return True


def collect_shakyo_kodomo_shokudo(
    window_start: date,
    window_end: date,
) -> list[RawEventRecord]:
    """
    前橋市HPからリンクされる「こどもの居場所一覧（こども食堂）」HTML を取得し、
    定期開催ルールが明確なこども食堂を [window_start, window_end] 内のイベントとして展開する。
    """
    html_text = _http_get_text(SHAKYO_KODOMO_SHOKUDO_PAGE_URL)
    entries = parse_shakyo_kodomo_shokudo_html(html_text)
    if not entries:
        raise ValueError("No kodomo shokudo entries parsed from Shakyo HTML")

    target_months: list[tuple[int, int]] = []
    cur_y, cur_m = window_start.year, window_start.month
    while (cur_y, cur_m) <= (window_end.year, window_end.month):
        target_months.append((cur_y, cur_m))
        cur_y, cur_m = _shift_year_month(cur_y, cur_m, 1)

    records: list[RawEventRecord] = []
    for entry in entries:
        if not _is_fixed_shokudo_schedule(entry.schedule_text):
            continue

        # 1行目（定期開催ルール本体）のみを使って展開し、2行目以降の特記事項（年1回8月調理実習等）の誤展開を防ぐ
        primary_rule_line = re.sub(r"\s+([）)])", r"\1", entry.schedule_text.splitlines()[0].strip())
        expanded: list[tuple[date, Optional[str], Optional[str]]] = []
        seen_dates: set[date] = set()
        for y, m in target_months:
            for ev_date, st, et in expand_schedule_rule(primary_rule_line, y, m):
                if not (window_start <= ev_date <= window_end):
                    continue
                # 年末年始（12/29〜1/3）は休止の可能性が高いため展開しない
                if (ev_date.month == 12 and ev_date.day >= 29) or (ev_date.month == 1 and ev_date.day <= 3):
                    continue
                if ev_date in seen_dates:
                    continue
                seen_dates.add(ev_date)
                expanded.append((ev_date, st, et))

        if not expanded:
            continue

        venue_name, address, facility_hint_id = _parse_shokudo_venue_and_address(entry.location_text)
        facility = resolve_facility(venue_name)
        requires_reservation = _infer_shokudo_reservation(entry.schedule_text, entry.activity_text)
        target_age = _infer_shokudo_target_age(entry.activity_text)

        source_url = (
            f"{SHAKYO_KODOMO_SHOKUDO_PAGE_URL}#{entry.anchor}"
            if entry.anchor
            else SHAKYO_KODOMO_SHOKUDO_PAGE_URL
        )
        sub_links = _build_related_links(
            primary_url=source_url,
            facility=facility,
            extra_related_urls=entry.external_urls,
        )

        activity_lines = _clean_shokudo_activity_lines(entry.activity_text, entry.name)
        summary_lines: list[str] = []
        if activity_lines:
            summary_lines.extend(activity_lines)
        else:
            summary_lines.append("地域で活動するこども食堂です。")
        summary_lines.append("")
        summary_lines.append(f"開催目安: {primary_rule_line}")
        summary_lines.append(
            "※定期開催予定のため、祝日・年末年始・都合等により変更または休止となる場合があります。最新の開催状況や申込方法は主催者のSNS・公式サイト等でご確認ください。"
        )
        description = "\n".join(summary_lines)

        for ev_date, st, et in expanded:
            records.append(
                RawEventRecord(
                    source_type=SourceType.MAEBASHI_SHAKYO,
                    source_url=source_url,
                    raw_title=entry.name,
                    event_date=ev_date,
                    raw_venue_name=venue_name,
                    raw_start_time=st,
                    raw_end_time=et,
                    raw_description=description,
                    raw_target_age=target_age,
                    raw_categories=["こども食堂"],
                    requires_reservation=requires_reservation,
                    address=address,
                    facility_hint_id=facility_hint_id,
                    sub_source_urls=list(sub_links),
                )
            )

    return records


def _shift_year_month(year: int, month: int, delta_months: int) -> tuple[int, int]:
    total_months = year * 12 + (month - 1) + delta_months
    shifted_year, zero_based_month = divmod(total_months, 12)
    return shifted_year, zero_based_month + 1


def compute_month_window(
    reference_date: date,
    past_months: int = 0,
    future_months: int = 3,
) -> tuple[date, date]:
    """
    基準日を含む「開始月の1日 〜 終了月の月末」の取得ウィンドウを返す。
    既定（past_months=0, future_months=3）は「当月1日 〜 3ヶ月先の月末（計4ヶ月）」。
    """
    start_year, start_month = _shift_year_month(reference_date.year, reference_date.month, -past_months)
    end_year, end_month = _shift_year_month(reference_date.year, reference_date.month, future_months)
    window_start = date(start_year, start_month, 1)
    last_day = calendar.monthrange(end_year, end_month)[1]
    window_end = date(end_year, end_month, last_day)
    return window_start, window_end


def collect_all_live_events(
    reference_date: Optional[date] = None,
    past_months: int = 0,
    future_months: int = 3,
) -> LiveCollectionResult:
    """全ライブソースから実イベントを一括収集する（シードフォールバックなし）"""
    today = reference_date or date.today()
    window_start, window_end = compute_month_window(
        reference_date=today,
        past_months=past_months,
        future_months=future_months,
    )

    result = LiveCollectionResult()
    city_titles: set[str] = set()

    try:
        city_items = collect_city_calendar_json(window_start, window_end)
        result.records.extend(city_items)
        result.source_counts["maebashi_city_hp"] = len(city_items)
        city_titles = {item.raw_title for item in city_items}
    except Exception as exc:
        result.source_counts["maebashi_city_hp"] = 0
        result.errors.append(f"maebashi_city_hp: {type(exc).__name__}: {exc}")

    try:
        city_update_items = collect_city_kosodate_updates_json(
            window_start,
            window_end,
            exclude_titles=city_titles,
        )
        result.records.extend(city_update_items)
        result.source_counts["maebashi_city_kosodate_updates"] = len(city_update_items)
    except Exception as exc:
        result.source_counts["maebashi_city_kosodate_updates"] = 0
        result.errors.append(f"maebashi_city_kosodate_updates: {type(exc).__name__}: {exc}")

    other_collectors = (
        ("kosodate_hiroba", collect_kosodate_hiroba_rss),
        ("shakyo_kosodate_salon_pdf", collect_shakyo_kosodate_salon_pdf),
        ("shakyo_kodomo_shokudo", collect_shakyo_kodomo_shokudo),
        ("igoo", collect_igoo_fullcal_json),
    )

    for source_name, collector_fn in other_collectors:
        try:
            items = collector_fn(window_start, window_end)
            result.records.extend(items)
            result.source_counts[source_name] = len(items)
        except Exception as exc:
            result.source_counts[source_name] = 0
            result.errors.append(f"{source_name}: {type(exc).__name__}: {exc}")

    return result
