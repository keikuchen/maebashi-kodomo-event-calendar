"""
前橋市子育てイベント情報収集スクレイパー・パーサーパッケージ
"""
from __future__ import annotations

from .city_hp_scraper import (
    CITY_HP_TARGET_PAGES,
    SAMPLE_CITY_HP_HTML,
    SAMPLE_INSTAGRAM_GRAPH_JSON,
    CityHpAndInstagramExtractor,
    PdfLink,
    extract_pdf_links_from_html,
)
from .igoo_scraper import (
    IGOO_EVENT_SEEDS,
    IgooScraper,
    is_child_friendly_event,
)
from .shakyo_scraper import (
    SHAKYO_SALON_SEEDS,
    ShakyoScraper,
    expand_schedule_rule,
    extract_time_range,
)

__all__ = [
    "CITY_HP_TARGET_PAGES",
    "CityHpAndInstagramExtractor",
    "IGOO_EVENT_SEEDS",
    "IgooScraper",
    "PdfLink",
    "SAMPLE_CITY_HP_HTML",
    "SAMPLE_INSTAGRAM_GRAPH_JSON",
    "SHAKYO_SALON_SEEDS",
    "ShakyoScraper",
    "expand_schedule_rule",
    "extract_pdf_links_from_html",
    "extract_time_range",
    "is_child_friendly_event",
]
