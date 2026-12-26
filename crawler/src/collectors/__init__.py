"""
前橋市の公式サイト群からリアルタイムで実在イベントのみを収集するライブコレクターパッケージ。
※本番データにダミー（シード）データを混入させないため、取得失敗時はシードへフォールバックせず
  該当ソースをスキップしてエラー情報を記録する。
"""
from __future__ import annotations

from datetime import date
from typing import Optional

from .common import (
    LiveCollectionResult,
    USER_AGENT,
    compute_month_window,
    extract_instagram_urls_from_html,
)
from .igoo import (
    IGOO_FULLCAL_BASE_URL,
    IgooEventDetail,
    collect_igoo_fullcal_json,
    parse_igoo_event_detail_html,
)
from .jidokan import (
    JIDOKAN_FACILITY_SPECS,
    JIDOKAN_LIST_PAGE_URL,
    JidokanFacilitySpec,
    JidokanNewsletterLink,
    JidokanParsedEvent,
    collect_jidokan_pdfs,
    find_jidokan_newsletter_pdfs,
    parse_jidokan_pdf_events,
)
from .kosodate_hiroba import (
    KOSODATE_HIROBA_FEED_URL,
    KOSODATE_HIROBA_NEWS_FEED_URL,
    KosodateHirobaEventDetail,
    collect_kosodate_hiroba_rss,
    parse_kosodate_hiroba_newsletter_text,
)
from .maebashi_city import (
    CITY_CALENDAR_JSON_URL,
    CITY_KOSODATE_UPDATES_JSON_URL,
    CityEventDetail,
    collect_city_calendar_json,
    collect_city_kosodate_updates_json,
    parse_city_event_detail_html,
)
from .shakyo_salon import (
    SHAKYO_KOSODATE_SALON_PAGE_URL,
    SHAKYO_SALON_RELATED_LINKS,
    ShakyoSalonRow,
    collect_shakyo_kosodate_salon_pdf,
    find_shakyo_salon_pdf_url,
    parse_shakyo_salon_pdf_rows,
)


def collect_all_live_events(
    reference_date: Optional[date] = None,
    past_months: int = 0,
    future_months: int = 2,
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
        ("maebashi_jidokan_pdf", collect_jidokan_pdfs),
        ("shakyo_kosodate_salon_pdf", collect_shakyo_kosodate_salon_pdf),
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
