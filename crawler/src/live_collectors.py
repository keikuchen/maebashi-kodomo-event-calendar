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

from dataclasses import dataclass, field
from datetime import date, timedelta
from html import unescape
import json
import re
from typing import Any, Optional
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


def collect_igoo_fullcal_json(window_start: date, window_end: date) -> list[RawEventRecord]:
    """3. まえばし igoo の Event Organiser FullCalendar AJAX JSON から子育て・親子向けイベントを収集"""
    query = urllib.parse.urlencode(
        {
            "action": "eventorganiser-fullcal",
            "start": window_start.isoformat(),
            "end": window_end.isoformat(),
        }
    )
    url = f"{IGOO_FULLCAL_BASE_URL}?{query}"
    raw_text = _http_get_text(url)
    items = json.loads(raw_text)
    if not isinstance(items, list):
        return []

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

        start_time = None if all_day else _extract_iso_time(start_raw)
        end_time = None if all_day else _extract_iso_time(end_raw)

        facility = resolve_facility(raw_venue)
        venue_name = facility.official_name if facility else raw_venue
        address = facility.address if (facility and facility.address) else None

        summary_parts = []
        if categories:
            summary_parts.append(f"カテゴリ: {'・'.join(categories)}")
        if raw_venue:
            summary_parts.append(f"会場: {raw_venue}")
        summary_parts.append("詳細はまえばし igoo のイベントページをご確認ください。")
        summary = " / ".join(summary_parts)

        for ev_date in _expand_date_span(start_date, end_date, window_start, window_end):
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
                    raw_target_age="",
                    raw_categories=categories,
                    requires_reservation=None,
                    address=address,
                    facility_hint_id=facility.id if facility else None,
                )
            )

    return records


def collect_all_live_events(
    reference_date: Optional[date] = None,
    past_days: int = 14,
    future_days: int = 90,
) -> LiveCollectionResult:
    """全ライブソースから実イベントを一括収集する（シードフォールバックなし）"""
    today = reference_date or date.today()
    window_start = today - timedelta(days=past_days)
    window_end = today + timedelta(days=future_days)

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
