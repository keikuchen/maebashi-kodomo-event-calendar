"""
前橋市子育てイベント 正規化・時刻/定期日程解析・5タグ分類・名寄せモジュール群
"""
from .age_normalizer import (
    AgeRangeResult,
    calculate_age_months,
    match_event_for_children,
    normalize_target_age,
)
from .deduplicator import (
    deduplicate_and_merge_events,
    normalize_record,
)
from .schedule_parser import (
    expand_schedule_rule,
    extract_time_range,
)
from .tag_classifier import classify_tags

__all__ = [
    "AgeRangeResult",
    "calculate_age_months",
    "match_event_for_children",
    "normalize_target_age",
    "classify_tags",
    "normalize_record",
    "deduplicate_and_merge_events",
    "extract_time_range",
    "expand_schedule_rule",
]
