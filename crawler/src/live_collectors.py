"""
ライブコレクター群の互換ファサード。
実体は `src.collectors` 配下の情報源別モジュール（`maebashi_city`, `kosodate_hiroba`, `shakyo_salon`, `igoo`, `common`）に分割されている。
"""
from __future__ import annotations

from .collectors import (  # noqa: F401
    CITY_CALENDAR_JSON_URL,
    CITY_KOSODATE_UPDATES_JSON_URL,
    CityEventDetail,
    IGOO_FULLCAL_BASE_URL,
    IgooEventDetail,
    JIDOKAN_FACILITY_SPECS,
    JIDOKAN_LIST_PAGE_URL,
    JidokanFacilitySpec,
    JidokanNewsletterLink,
    JidokanParsedEvent,
    KOSODATE_HIROBA_FEED_URL,
    KOSODATE_HIROBA_NEWS_FEED_URL,
    KosodateHirobaEventDetail,
    LiveCollectionResult,
    SHAKYO_KOSODATE_SALON_PAGE_URL,
    SHAKYO_SALON_RELATED_LINKS,
    ShakyoSalonRow,
    USER_AGENT,
    collect_all_live_events,
    collect_city_calendar_json,
    collect_city_kosodate_updates_json,
    collect_igoo_fullcal_json,
    collect_jidokan_pdfs,
    collect_kosodate_hiroba_rss,
    collect_shakyo_kosodate_salon_pdf,
    compute_month_window,
    extract_instagram_urls_from_html,
    find_jidokan_newsletter_pdfs,
    find_shakyo_salon_pdf_url,
    parse_city_event_detail_html,
    parse_igoo_event_detail_html,
    parse_jidokan_pdf_events,
    parse_kosodate_hiroba_newsletter_text,
    parse_shakyo_salon_pdf_rows,
)
