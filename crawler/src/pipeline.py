"""
前橋市子育てイベント収集・AI構造化・5タグ分類・名寄せ 統合パイプライン
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date
import json
from typing import Optional

from .models import EventTag, NormalizedEvent, RawEventRecord
from .normalizers import (
    deduplicate_and_merge_events,
    match_event_for_children,
)
from .scrapers.city_hp_scraper import CityHpAndInstagramExtractor
from .scrapers.igoo_scraper import IgooScraper
from .scrapers.shakyo_scraper import ShakyoScraper


MAX_CHILD_LABEL_LENGTH = 6


@dataclass(frozen=True)
class ChildProfile:
    """子どものプロフィール（最大6文字のラベル名＋生年月日）"""
    label: str
    birth_date: date

    def __post_init__(self) -> None:
        cleaned = self.label.strip()
        if not cleaned:
            raise ValueError("子どものラベル名は1文字以上で指定してください")
        if len(cleaned) > MAX_CHILD_LABEL_LENGTH:
            raise ValueError(
                f"子どものラベル名は最大{MAX_CHILD_LABEL_LENGTH}文字までです（入力値: '{cleaned}' [{len(cleaned)}文字]）"
            )

    @staticmethod
    def default_label(index_one_based: int) -> str:
        """デフォルトラベル（第一子、第二子、第三子...）を返す"""
        kanji_numbers = {
            1: "第一子",
            2: "第二子",
            3: "第三子",
            4: "第四子",
            5: "第五子",
            6: "第六子",
            7: "第七子",
            8: "第八子",
            9: "第九子",
            10: "第十子",
        }
        return kanji_numbers.get(index_one_based, f"第{index_one_based}子")[:MAX_CHILD_LABEL_LENGTH]


@dataclass
class FilteredEventItem:
    """ユーザーの子ども設定に応じてフィルタリングされたカレンダー表示用イベント"""
    event: NormalizedEvent
    matched_child_labels: list[str]


class MaebashiEventPipeline:
    """4大情報源からのデータ収集・正規化・5タグ分類・名寄せ・年齢フィルタ統合パイプライン"""

    def __init__(self) -> None:
        self.shakyo_scraper = ShakyoScraper()
        self.igoo_scraper = IgooScraper()
        self.city_ig_extractor = CityHpAndInstagramExtractor()

    def collect_raw_events(
        self,
        year: int,
        month: int,
        use_live_network: bool = False,
    ) -> list[RawEventRecord]:
        """各情報源から指定年月のRawEventRecordを収集する"""
        records: list[RawEventRecord] = []

        # 1. 前橋市社会福祉協議会（子育てサロン：「第○何曜日」を当月カレンダー日付へ展開）
        records.extend(
            self.shakyo_scraper.fetch_events(
                year=year,
                month=month,
                use_live=use_live_network,
            )
        )

        # 2. まえばし igoo（親子・キッズ向けフィルタ適用済み）
        records.extend(
            self.igoo_scraper.fetch_events(
                year=year,
                month=month,
                use_live=use_live_network,
            )
        )

        # 3. 前橋市公式HP（支援センター・児童館・児童文化センター）＆ Instagram
        if use_live_network and hasattr(self.city_ig_extractor, "fetch_events"):
            records.extend(
                self.city_ig_extractor.fetch_events(
                    year=year,
                    month=month,
                    use_live=use_live_network,
                )
            )
        elif hasattr(self.city_ig_extractor, "get_seed_records"):
            records.extend(self.city_ig_extractor.get_seed_records(year=year, month=month))

        return records

    def run(
        self,
        year: int,
        month: int,
        children: Optional[list[ChildProfile]] = None,
        include_ambiguous_age: bool = True,
        use_live_network: bool = False,
    ) -> list[FilteredEventItem]:
        """収集 → 正規化・5タグ分類・名寄せ → 子ども月齢フィルタを一括実行する"""
        raw_records = self.collect_raw_events(
            year=year,
            month=month,
            use_live_network=use_live_network,
        )
        normalized_events = deduplicate_and_merge_events(raw_records)

        # 全件の不変条件バリデーション（タグが5種類の単一単語か等）
        for ev in normalized_events:
            ev.validate()

        if not children:
            # 子ども未登録時は年齢不明設定に応じて全件返却
            result: list[FilteredEventItem] = []
            for ev in normalized_events:
                if ev.is_age_ambiguous and not include_ambiguous_age:
                    continue
                result.append(FilteredEventItem(event=ev, matched_child_labels=[]))
            return result

        child_tuples = [(c.label, c.birth_date) for c in children]
        filtered: list[FilteredEventItem] = []
        for ev in normalized_events:
            should_show, matched_labels = match_event_for_children(
                event=ev,
                children=child_tuples,
                include_ambiguous=include_ambiguous_age,
            )
            if should_show:
                filtered.append(
                    FilteredEventItem(
                        event=ev,
                        matched_child_labels=matched_labels,
                    )
                )
        return filtered


def format_events_as_json(items: list[FilteredEventItem]) -> str:
    """結果を確認しやすいJSON文字列にシリアライズする"""
    payload = []
    for item in items:
        ev = item.event
        payload.append(
            {
                "id": ev.id,
                "facility_id": ev.facility_id,
                "dedup_key": ev.dedup_key,
                "title": ev.title,
                "event_date": ev.event_date.isoformat(),
                "start_time": ev.start_time.strftime("%H:%M") if ev.start_time else None,
                "end_time": ev.end_time.strftime("%H:%M") if ev.end_time else None,
                "venue_name": ev.venue_name,
                "min_age_months": ev.min_age_months,
                "max_age_months": ev.max_age_months,
                "is_age_ambiguous": ev.is_age_ambiguous,
                "target_age_raw_text": ev.target_age_raw_text,
                "tags": [t.value if isinstance(t, EventTag) else str(t) for t in ev.tags],
                "matched_child_labels": item.matched_child_labels,
                "requires_reservation": ev.requires_reservation,
                "primary_source_url": ev.primary_source_url,
                "sub_source_urls": ev.sub_source_urls,
                "is_cancelled": ev.is_cancelled,
            }
        )
    return json.dumps(payload, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    pipeline = MaebashiEventPipeline()
    sample_children = [
        ChildProfile(label=ChildProfile.default_label(1), birth_date=date(2023, 6, 15)),  # 第一子 (約3歳)
        ChildProfile(label=ChildProfile.default_label(2), birth_date=date(2026, 4, 10)),  # 第二子 (0歳児)
    ]
    results = pipeline.run(
        year=2026,
        month=11,
        children=sample_children,
        include_ambiguous_age=True,
    )
    print(f"Total matched events for 2026-11: {len(results)}")
    print(format_events_as_json(results[:5]))
