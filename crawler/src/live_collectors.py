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
from html import unescape
from html.parser import HTMLParser
import json
import re
import time
from typing import Any, Optional
import unicodedata
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from .facilities import resolve_facility
from .models import RawEventRecord, SourceType
from .scrapers.igoo_scraper import is_child_friendly_event
from .scrapers.shakyo_scraper import extract_time_range

USER_AGENT = "MaebashiKosodateCalendarBot/1.0 (+https://github.com/keikuchen/maebashi-kodomo-event-calendar)"

CITY_CALENDAR_JSON_URL = "https://www.city.maebashi.gunma.jp/calendar.json"
KOSODATE_HIROBA_FEED_URL = "https://kosodate-hiroba.jp/events/feed/"
IGOO_FULLCAL_BASE_URL = "https://www.igoo.info/wp/wp-admin/admin-ajax.php"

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
    "確定申告",
    "税金",
    "納税",
    "市議会",
    "定例会",
    "選挙",
    "就職相談",
    "就活出張相談",
    "合同企業説明会",
    "事業者向け",
    "企業向け",
    "高齢者",
    "介護予防",
    "シニア",
    "婚活",
    "献血",
    "防災講座",
    "創業",
)


@dataclass
class LiveCollectionResult:
    records: list[RawEventRecord] = field(default_factory=list)
    source_counts: dict[str, int] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


def _http_get_text(url: str, timeout: float = 20.0) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json, application/xml, text/xml, text/html, */*",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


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


def collect_city_calendar_json(window_start: date, window_end: date) -> list[RawEventRecord]:
    """1. 前橋市公式HP calendar.json から実イベントを収集"""
    raw_text = _http_get_text(CITY_CALENDAR_JSON_URL)
    items = json.loads(raw_text)
    if not isinstance(items, list):
        return []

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

        event_meta = item.get("event") if isinstance(item.get("event"), dict) else {}
        place = str(event_meta.get("event_place") or "").strip()
        event_type = str(event_meta.get("event_type_name") or "").strip()
        fields = event_meta.get("event_fields") if isinstance(event_meta.get("event_fields"), list) else []
        field_names = [str(f) for f in fields if f]

        combined_check = f"{title} {place} {event_type} {' '.join(field_names)}"
        if any(k in combined_check for k in CITY_ADULT_ONLY_KEYWORDS):
            continue

        # 予約要否（前橋市公式JSONの event_proposal_flag: 1=要申込, 0=申込不要）
        proposal_flag = event_meta.get("event_proposal_flag")
        requires_reservation: Optional[bool] = None
        if proposal_flag in (1, "1", True):
            requires_reservation = True
        elif proposal_flag in (0, "0", False):
            requires_reservation = False

        # タイトル先頭の【○○公民館】などから会場補完
        if not place:
            m_venue = re.match(r"【([^】]+)】", title)
            place = m_venue.group(1).strip() if m_venue else "前橋市内"

        facility = resolve_facility(place) or resolve_facility(title)
        venue_name = facility.official_name if facility else place
        address = facility.address if (facility and facility.address) else None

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

        description_parts = []
        if event_type:
            description_parts.append(f"区分: {event_type}")
        if place:
            description_parts.append(f"会場: {place}")
        if requires_reservation is True:
            description_parts.append("事前申込が必要です。詳細は前橋市公式ページをご確認ください。")
        elif requires_reservation is False:
            description_parts.append("詳細は前橋市公式ページをご確認ください。")
        description = " / ".join(description_parts)

        for ev_date in sorted(expanded_dates):
            records.append(
                RawEventRecord(
                    source_type=SourceType.MAEBASHI_CITY_HP,
                    source_url=url,
                    raw_title=title,
                    event_date=ev_date,
                    raw_venue_name=venue_name,
                    raw_start_time=None,
                    raw_end_time=None,
                    raw_description=description,
                    raw_target_age="",
                    raw_categories=[event_type] if event_type else [],
                    requires_reservation=requires_reservation,
                    address=address,
                    facility_hint_id=facility.id if facility else None,
                )
            )

    return records


def collect_kosodate_hiroba_rss(window_start: date, window_end: date) -> list[RawEventRecord]:
    """2. 前橋市子育てひろば（元気21）公式イベント RSS フィードから実イベントを収集"""
    xml_text = _http_get_text(KOSODATE_HIROBA_FEED_URL)
    root = ET.fromstring(xml_text)
    channel = root.find("channel")
    if channel is None:
        return []

    content_ns = "{http://purl.org/rss/1.0/modules/content/}encoded"
    facility = resolve_facility("前橋市子育てひろば", hint_id="genki21_hiroba")

    records: list[RawEventRecord] = []
    for item in channel.findall("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        if not title or not link:
            continue
        if any(k in title for k in NON_EVENT_TITLES):
            continue
        # 保護者向けの就活・仕事相談などは子育てひろば内でも対象外とするか？
        # 子育て中の保護者向けサービスとしてひろば公式に掲載されているため基本含める

        encoded_html = item.findtext(content_ns) or item.findtext("description") or ""
        plain_text = _strip_html(encoded_html)

        ev_date = _parse_jp_date(plain_text)
        if ev_date is None:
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
        summary = " ".join(summary_lines).strip()
        if not summary:
            summary = f"前橋市子育てひろば（前橋プラザ元気21 3階）で開催される「{title}」です。詳細は公式ページをご確認ください。"

        records.append(
            RawEventRecord(
                source_type=SourceType.MAEBASHI_CITY_HP,
                source_url=link,
                raw_title=title,
                event_date=ev_date,
                raw_venue_name=facility.official_name if facility else "前橋市子育てひろば",
                raw_start_time=start_time,
                raw_end_time=end_time,
                raw_description=summary,
                raw_target_age="0歳〜未就学児と保護者",
                raw_categories=["子育てひろば"],
                requires_reservation=None,
                address=facility.address if facility else "前橋市本町二丁目12番1号 前橋プラザ元気21 3階",
                facility_hint_id=facility.id if facility else "genki21_hiroba",
            )
        )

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
    # 電話番号を除去
    cleaned = re.sub(
        r"(?:[・\-]\s*)?(?:TEL|電話|☎)\s*[：:]?\s*0\d{1,4}[-(]\d{1,4}[-)]\d{3,4}",
        "",
        cleaned,
        flags=re.I,
    )
    cleaned = re.sub(r"\b0\d{1,4}-\d{1,4}-\d{3,4}\b", "", cleaned)
    lines = []
    for line in cleaned.splitlines():
        s = " ".join(line.split()).strip()
        if not s or s in ("・", "-"):
            continue
        lines.append(s)
    return "\n".join(lines).strip()


def _truncate_text(text: str, max_chars: int = 320) -> str:
    """概要文を読みやすい長さに収める（途中で不自然に切れないよう改行・句点を優先）"""
    if len(text) <= max_chars:
        return text
    snippet = text[:max_chars]
    # 後半に改行や句点があればそこで綺麗に区切る
    for sep in ("\n", "。", "！", "!"):
        pos = snippet.rfind(sep)
        if pos >= int(max_chars * 0.55):
            return snippet[: pos + (0 if sep == "\n" else 1)].rstrip() + "…"
    return snippet.rstrip() + "…"


def _infer_igoo_reservation(registration_text: str) -> Optional[bool]:
    """igoo 詳細ページの「申込・受付方法」テキストから予約要否を判定する"""
    if not registration_text:
        return None
    norm = unicodedata.normalize("NFKC", registration_text)
    has_required = any(
        k in norm
        for k in ("要予約", "要申込", "要申込み", "事前予約", "事前申込", "事前申込み", "予約制", "申込フォーム", "申込みフォーム", "応募フォーム", "先着", "抽選", "電話予約", "メールで申込", "メールにて申込")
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
    for label, value, links in parser.rows:
        if not value and not links:
            continue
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
            parts.append(_truncate_text(detail.content_text, max_chars=320))
        meta_lines: list[str] = []
        if detail.time_text and _is_multi_slot_time_text(
            detail.time_text, detail.start_time, detail.end_time
        ):
            compact_time = " / ".join(line.strip() for line in detail.time_text.splitlines() if line.strip())
            meta_lines.append(f"時間: {_truncate_text(compact_time, max_chars=100)}")
        if detail.fee_text:
            compact_fee = " ".join(detail.fee_text.split())
            meta_lines.append(f"料金: {_truncate_text(compact_fee, max_chars=80)}")
        if detail.registration_text:
            compact_reg = " ".join(detail.registration_text.split())
            meta_lines.append(f"申込・受付: {_truncate_text(compact_reg, max_chars=80)}")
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
    collectors = (
        ("maebashi_city_hp", collect_city_calendar_json),
        ("kosodate_hiroba", collect_kosodate_hiroba_rss),
        ("igoo", collect_igoo_fullcal_json),
    )

    for source_name, collector_fn in collectors:
        try:
            items = collector_fn(window_start, window_end)
            result.records.extend(items)
            result.source_counts[source_name] = len(items)
        except Exception as exc:
            result.source_counts[source_name] = 0
            result.errors.append(f"{source_name}: {type(exc).__name__}: {exc}")

    return result
