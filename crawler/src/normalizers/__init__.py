"""
前橋市子育てイベント AI構造化・5タグ分類・名寄せモジュール群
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
from .tag_classifier import classify_tags

__all__ = [
    "AgeRangeResult",
    "calculate_age_months",
    "match_event_for_children",
    "normalize_target_age",
    "classify_tags",
    "normalize_record",
    "deduplicate_and_merge_events",
]
