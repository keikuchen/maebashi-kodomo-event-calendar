"""
前橋市の実イベントをライブ収集・5タグ分類・名寄せし、
CMP ネイティブアプリがそのまま Ktor で読み込める JSON (`data/events.json`) として出力する CLI。

※本番データへ嘘の情報を混ぜないため、シード（ダミー）データは一切使用しない。
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import uuid

from .live_collectors import collect_all_live_events, compute_month_window
from .models import EventTag, NormalizedEvent
from .normalizers import deduplicate_and_merge_events

JST = timezone(timedelta(hours=9))
EVENT_ID_NAMESPACE = uuid.UUID("8b25a9e4-3e53-4c9a-9f61-5f4d21b9d721")


def deterministic_event_id(dedup_key: str) -> str:
    """同じイベントに対して毎回同一の ID を生成する（ユーザーの「行く/興味あり」状態を維持するため）"""
    return str(uuid.uuid5(EVENT_ID_NAMESPACE, dedup_key))


def serialize_event_for_app(event: NormalizedEvent) -> dict:
    """CMP アプリの `ChildEvent` (@Serializable) と 1:1 対応する camelCase JSON オブジェクトに変換"""
    return {
        "id": deterministic_event_id(event.dedup_key),
        "facilityId": event.facility_id,
        "dedupKey": event.dedup_key,
        "title": event.title,
        "summary": event.summary,
        "eventDate": event.event_date.isoformat(),
        "startTime": event.start_time.strftime("%H:%M") if event.start_time else None,
        "endTime": event.end_time.strftime("%H:%M") if event.end_time else None,
        "venueName": event.venue_name,
        "address": event.address,
        "minAgeMonths": event.min_age_months,
        "maxAgeMonths": event.max_age_months,
        "isAgeAmbiguous": event.is_age_ambiguous,
        "targetAgeRawText": event.target_age_raw_text,
        "requiresReservation": event.requires_reservation,
        "tags": [t.value if isinstance(t, EventTag) else str(t) for t in event.tags],
        "primarySourceUrl": event.primary_source_url,
        "subSourceUrls": list(event.sub_source_urls),
        "isCancelled": event.is_cancelled,
    }


def export_live_events_json(
    output_path: Path,
    reference_date: date | None = None,
    past_months: int = 0,
    future_months: int = 3,
) -> dict:
    today = reference_date or datetime.now(JST).date()
    window_start, window_end = compute_month_window(
        reference_date=today,
        past_months=past_months,
        future_months=future_months,
    )

    collection = collect_all_live_events(
        reference_date=today,
        past_months=past_months,
        future_months=future_months,
    )

    normalized = deduplicate_and_merge_events(collection.records)
    for ev in normalized:
        ev.validate()

    # 開催日 → 開始時刻 → タイトル順で安定ソート（Git diff を最小化）
    normalized.sort(
        key=lambda e: (
            e.event_date.isoformat(),
            e.start_time.strftime("%H:%M") if e.start_time else "99:99",
            e.title,
            e.dedup_key,
        )
    )

    payload = {
        "schemaVersion": 1,
        "generatedAt": datetime.now(JST).isoformat(timespec="seconds"),
        "windowStart": window_start.isoformat(),
        "windowEnd": window_end.isoformat(),
        "sourceCounts": collection.source_counts,
        "errors": collection.errors,
        "events": [serialize_event_for_app(ev) for ev in normalized],
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(
        description="前橋市の公式情報源から実イベントを収集し、アプリ配信用の JSON を生成します。"
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).resolve().parents[2] / "data" / "events.json",
        help="出力先 JSON パス（デフォルト: <repo_root>/data/events.json）",
    )
    parser.add_argument("--past-months", type=int, default=0)
    parser.add_argument("--future-months", type=int, default=3)
    args = parser.parse_args()

    payload = export_live_events_json(
        output_path=args.output,
        past_months=args.past_months,
        future_months=args.future_months,
    )
    print(
        f"Exported {len(payload['events'])} real events to {args.output} "
        f"(sources={payload['sourceCounts']}, errors={len(payload['errors'])})"
    )
    if payload["errors"]:
        for err in payload["errors"]:
            print(f"[WARN] {err}", file=sys.stderr)
    # すべてのソースが全滅して0件になった場合は CI を失敗させ、古い正常データを上書きしない
    if len(payload["events"]) == 0 and len(payload["errors"]) == len(payload["sourceCounts"]):
        print("[ERROR] All live sources failed. Aborting.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
