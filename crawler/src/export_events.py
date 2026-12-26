"""
前橋市の実イベントをライブ収集・5タグ分類・名寄せし、
CMP ネイティブアプリがそのまま Ktor で読み込める JSON (`data/events.json`) として出力する CLI。

※本番データへ嘘の情報を混ぜないため、シード（ダミー）データは一切使用しない。
※一部ソースのみが一時エラー（HTTP 403/503・タイムアウト等）で失敗した場合は、
  `--previous-events` で渡された前回取得済み JSON から該当ソースの対象期間内イベントのみを保持し、
  一時障害で既存イベントがカレンダーから消失しないようにする。
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import sys
from typing import Optional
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


def infer_collector_names_for_serialized_event(ev: dict) -> tuple[str, ...]:
    """シリアライズ済みイベントの primarySourceUrl から元コレクター候補（優先順）を推定する"""
    url = str(ev.get("primarySourceUrl") or "").lower()
    if "mae-shakyo.or.jp" in url:
        return ("shakyo_kosodate_salon_pdf",)
    if "kosodate-hiroba.jp" in url:
        return ("kosodate_hiroba",)
    if "igoo.info" in url:
        return ("igoo",)
    if "city.maebashi.gunma.jp/material/files/" in url and url.endswith(".pdf"):
        return ("maebashi_jidokan_pdf",)
    if "city.maebashi.gunma.jp/soshiki/kodomomiraibu/kodomoshisetsu/gyomu/3/2/3803.html" in url:
        return ("maebashi_jidokan_pdf",)
    if "city.maebashi.gunma.jp/kosodate_kyoiku/" in url:
        # /kosodate_kyoiku/ 配下は市イベントカレンダー(maebashi_city_hp)と
        # 子育て新着(maebashi_city_kosodate_updates)のどちらからも取得され得る
        return ("maebashi_city_kosodate_updates", "maebashi_city_hp")
    if "city.maebashi.gunma.jp" in url:
        return ("maebashi_city_hp",)
    return ()


def _extract_failed_source_names(
    errors: list[str],
    source_counts: dict[str, int],
) -> set[str]:
    failed: set[str] = set()
    for err in errors:
        if ":" not in err:
            continue
        source_name = err.split(":", 1)[0].strip()
        if source_name and source_counts.get(source_name, 0) == 0:
            failed.add(source_name)
    return failed


def _preserve_failed_source_events(
    fresh_serialized: list[dict],
    failed_sources: set[str],
    previous_events_path: Optional[Path],
    window_start: date,
    window_end: date,
) -> tuple[list[dict], dict[str, int]]:
    """
    取得失敗したソースについて、前回公開済み JSON から対象期間 [window_start, window_end] 内の
    イベントを抽出して保持する（取得成功したソースのデータは最新で洗い替える）。
    """
    if not failed_sources or previous_events_path is None or not previous_events_path.exists():
        return [], {}

    try:
        prev_payload = json.loads(previous_events_path.read_text(encoding="utf-8"))
        prev_events = prev_payload.get("events", [])
        if not isinstance(prev_events, list):
            return [], {}
    except Exception:
        return [], {}

    start_iso = window_start.isoformat()
    end_iso = window_end.isoformat()
    fresh_ids = {str(e.get("id") or "") for e in fresh_serialized}
    fresh_dedup_keys = {str(e.get("dedupKey") or "") for e in fresh_serialized}

    preserved: list[dict] = []
    preserved_counts: dict[str, int] = {}

    for prev_ev in prev_events:
        if not isinstance(prev_ev, dict):
            continue
        candidate_sources = infer_collector_names_for_serialized_event(prev_ev)
        matched_source = next((s for s in candidate_sources if s in failed_sources), None)
        if matched_source is None:
            continue
        ev_date_str = str(prev_ev.get("eventDate") or "")
        if not (start_iso <= ev_date_str <= end_iso):
            continue
        ev_id = str(prev_ev.get("id") or "")
        dedup_key = str(prev_ev.get("dedupKey") or "")
        if (ev_id and ev_id in fresh_ids) or (dedup_key and dedup_key in fresh_dedup_keys):
            continue
        preserved.append(prev_ev)
        preserved_counts[matched_source] = preserved_counts.get(matched_source, 0) + 1
        if ev_id:
            fresh_ids.add(ev_id)
        if dedup_key:
            fresh_dedup_keys.add(dedup_key)

    return preserved, preserved_counts


def export_live_events_json(
    output_path: Path,
    reference_date: date | None = None,
    past_months: int = 0,
    future_months: int = 2,
    previous_events_path: Optional[Path] = None,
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

    fresh_serialized = [serialize_event_for_app(ev) for ev in normalized]
    failed_sources = _extract_failed_source_names(collection.errors, collection.source_counts)
    preserved_events, preserved_counts = _preserve_failed_source_events(
        fresh_serialized=fresh_serialized,
        failed_sources=failed_sources,
        previous_events_path=previous_events_path,
        window_start=window_start,
        window_end=window_end,
    )

    all_events = fresh_serialized + preserved_events
    # 開催日 → 開始時刻 → タイトル順で安定ソート（Git diff を最小化）
    all_events.sort(
        key=lambda e: (
            str(e.get("eventDate") or ""),
            str(e.get("startTime") or "99:99"),
            str(e.get("title") or ""),
            str(e.get("dedupKey") or ""),
        )
    )

    payload = {
        "schemaVersion": 1,
        "generatedAt": datetime.now(JST).isoformat(timespec="seconds"),
        "windowStart": window_start.isoformat(),
        "windowEnd": window_end.isoformat(),
        "sourceCounts": collection.source_counts,
        "preservedCounts": preserved_counts,
        "errors": collection.errors,
        "events": all_events,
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
    parser.add_argument(
        "--previous-events",
        type=Path,
        default=None,
        help="前回公開済みの events.json パス（一部ソース失敗時に該当ソースの既存イベントを保持する）",
    )
    parser.add_argument("--past-months", type=int, default=0)
    parser.add_argument("--future-months", type=int, default=2)
    args = parser.parse_args()

    payload = export_live_events_json(
        output_path=args.output,
        past_months=args.past_months,
        future_months=args.future_months,
        previous_events_path=args.previous_events,
    )
    print(
        f"Exported {len(payload['events'])} real events to {args.output} "
        f"(sources={payload['sourceCounts']}, preserved={payload['preservedCounts']}, errors={len(payload['errors'])})"
    )
    if payload["errors"]:
        for err in payload["errors"]:
            print(f"[WARN] {err}", file=sys.stderr)
    # すべてのソースが全滅した場合は CI を失敗させ、古い正常データを上書きしない
    if (
        len(payload["sourceCounts"]) > 0
        and len(payload["errors"]) >= len(payload["sourceCounts"])
        and sum(payload["sourceCounts"].values()) == 0
    ):
        print("[ERROR] All live sources failed. Aborting.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
