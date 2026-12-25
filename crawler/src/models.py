"""
前橋市子育てイベント収集・名寄せパイプライン 共通データモデル (Single Source of Truth)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, time
from enum import Enum
from typing import Optional
import uuid


class EventTag(str, Enum):
    """ユーザー仕様で定められた5つの単一単語タグ"""
    MOVE = "動く"   # 体操、ヨガ、ベビーマッサージ、園庭開放、水遊び、外遊び 等
    MAKE = "作る"   # 工作、制作、手形アート、クッキング、ワークショップ 等
    LISTEN = "聴く" # リトミック、コンサート、音楽、うた、楽器、おはなし会、読み聞かせ 等
    WATCH = "見る"  # プラネタリウム、映画、人形劇、パネルシアター、観劇 等
    TALK = "話す"   # 子育てサロン、交流会、誕生会、身体測定、育児相談、栄養相談 等

    @classmethod
    def values(cls) -> set[str]:
        return {tag.value for tag in cls}


class SourceType(str, Enum):
    MAEBASHI_CITY_HP = "maebashi_city_hp"
    MAEBASHI_SHAKYO = "maebashi_shakyo"
    IGOO = "igoo"
    INSTAGRAM = "instagram"


@dataclass
class RawEventRecord:
    """各クローラーが情報源から抽出した生データ（正規化・名寄せ前）"""
    source_type: SourceType
    source_url: str
    raw_title: str
    event_date: date
    raw_venue_name: str
    raw_start_time: Optional[str] = None
    raw_end_time: Optional[str] = None
    raw_description: str = ""
    raw_target_age: str = ""
    raw_categories: list[str] = field(default_factory=list)
    requires_reservation: Optional[bool] = None
    address: Optional[str] = None
    is_cancelled: bool = False
    facility_hint_id: Optional[str] = None
    sub_source_urls: list[str] = field(default_factory=list)


@dataclass
class NormalizedEvent:
    """正規化・タグ付け・名寄せ後のイベントデータ（Supabase `events` テーブル対応）"""
    id: str
    facility_id: Optional[str]
    dedup_key: str
    title: str
    summary: str
    event_date: date
    start_time: Optional[time]
    end_time: Optional[time]
    venue_name: str
    min_age_months: Optional[int]
    max_age_months: Optional[int]
    is_age_ambiguous: bool
    target_age_raw_text: str
    requires_reservation: Optional[bool]
    tags: list[EventTag]
    primary_source_url: str
    sub_source_urls: list[str] = field(default_factory=list)
    address: Optional[str] = None
    is_cancelled: bool = False

    def validate(self) -> None:
        """QA検証用の不変条件チェック"""
        if not self.title.strip():
            raise ValueError("title must not be empty")
        if not self.tags:
            raise ValueError(f"Event '{self.title}' must have at least one tag")
        for tag in self.tags:
            if not isinstance(tag, EventTag) and tag not in EventTag.values():
                raise ValueError(f"Invalid tag detected: {tag}")
        if (
            self.min_age_months is not None
            and self.max_age_months is not None
            and self.min_age_months > self.max_age_months
        ):
            raise ValueError(
                f"min_age_months ({self.min_age_months}) > max_age_months ({self.max_age_months})"
            )

    @staticmethod
    def create_id() -> str:
        return str(uuid.uuid4())
