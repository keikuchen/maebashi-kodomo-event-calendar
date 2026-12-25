"""
前橋市子育てひろば（元気21・親子元気ルーム）公式 RSS ＆ 月別おたより PDF コレクター
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date
from email.utils import parsedate_to_datetime
import re
import time
from typing import Optional
import unicodedata
import urllib.error
import xml.etree.ElementTree as ET

from ..facilities import resolve_facility
from ..models import RawEventRecord, SourceType
from ..pdf_text import extract_pdf_text
from ..normalizers.schedule_parser import extract_time_range
from .common import (
    NON_EVENT_TITLES,
    _http_get_bytes,
    _http_get_text,
    _infer_igoo_reservation,
    _parse_jp_date,
    _scrub_pii,
    _strip_html,
    _truncate_text,
)

KOSODATE_HIROBA_FEED_URL = "https://kosodate-hiroba.jp/events/feed/"
KOSODATE_HIROBA_NEWS_FEED_URL = "https://kosodate-hiroba.jp/feed/"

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
