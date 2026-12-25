"""
共通ユーティリティ（ウィンドウ計算・施設マスタ・関連リンク抽出・HTTP リトライ・部分失敗時の前回イベント保持）のユニットテスト
"""
from __future__ import annotations

from datetime import date
import json
import os
import sys
import unittest
from unittest.mock import patch

CRAWLER_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if CRAWLER_ROOT not in sys.path:
    sys.path.insert(0, CRAWLER_ROOT)

from src.collectors.common import (
    _build_related_links,
    compute_month_window,
    extract_instagram_urls_from_html,
)
from src.collectors.igoo import parse_igoo_event_detail_html
from src.collectors.maebashi_city import parse_city_event_detail_html
from src.facilities import resolve_facility


class TestMonthWindowCalculation(unittest.TestCase):
    def test_default_three_month_window_spans_first_to_last_day(self) -> None:
        # 2026年12月21日基準 → 2026-12-01 〜 2027-02-28（年跨ぎ・平年2月末）
        self.assertEqual(
            compute_month_window(date(2026, 12, 21)),
            (date(2026, 12, 1), date(2027, 2, 28)),
        )
        # うるう年の2月末（29日）
        self.assertEqual(
            compute_month_window(date(2027, 12, 15)),
            (date(2027, 12, 1), date(2028, 2, 29)),
        )
        # 31日がある月末
        self.assertEqual(
            compute_month_window(date(2026, 11, 30)),
            (date(2026, 11, 1), date(2027, 1, 31)),
        )
        # 過去月・任意未来月指定も可能
        self.assertEqual(
            compute_month_window(date(2026, 1, 10), past_months=1, future_months=2),
            (date(2025, 12, 1), date(2026, 3, 31)),
        )



class TestFacilityMasterResolution(unittest.TestCase):
    def test_naming_rights_and_community_centers_resolve_with_addresses(self) -> None:
        genki = resolve_facility("ミヤケン元気21")
        self.assertIsNotNone(genki)
        self.assertEqual(genki.id, "genki21")
        self.assertEqual(genki.address, "前橋市本町二丁目12番1号")

        # 「前橋プラザ元気21」単独は建物全体へ、子施設名付きは個別施設へ正確に解決されること
        self.assertEqual(resolve_facility("前橋プラザ元気21").id, "genki21")
        self.assertEqual(resolve_facility("前橋プラザ元気21 子育てひろば").id, "genki21_hiroba")
        self.assertEqual(resolve_facility("前橋プラザ元気21 中央公民館").id, "chuo_kominkan")

        # 地区コミュニティセンター・公民館・商店街・シネマハウスの住所解決
        daiyon = resolve_facility("第四コミュニティセンター 2階 いきいき談話室")
        self.assertEqual(daiyon.id, "daiyon_community")
        self.assertEqual(daiyon.address, "前橋市日吉町二丁目17番地10")

        self.assertEqual(resolve_facility("城南公民館").address, "前橋市二之宮町1320番地1")
        self.assertEqual(resolve_facility("前橋シネマハウス").address, "前橋市千代田町五丁目1番16号")
        self.assertEqual(resolve_facility("前橋中央通り商店街").address, "前橋市千代田町二丁目")
        self.assertEqual(resolve_facility("K'BIXまえばし福祉会館 2階").id, "sogo_fukushi_kaikan")

        # 「前橋市内」などの汎用文字列が別施設へ誤一致しないこと
        self.assertIsNone(resolve_facility("前橋市内"))
        self.assertIsNone(resolve_facility("前橋市"))

        # 前橋市保健センターの住所解決
        hoken = resolve_facility("前橋市保健センター 4階会議室")
        self.assertIsNotNone(hoken)
        self.assertEqual(hoken.id, "maebashi_hoken_center")
        self.assertEqual(hoken.address, "前橋市朝日町三丁目36番17号")



class TestOrganizerInstagramRelatedLinks(unittest.TestCase):
    def test_extract_instagram_urls_filters_portal_and_generic_paths(self) -> None:
        html = """
        <a href="https://www.instagram.com/igoo_maebashi/">ポータル公式</a>
        <a href="https://www.instagram.com/explore/tags/maebashi/">タグ</a>
        <a href="https://instagram.com/m_childrenfes2026?hl=ja">イベント公式</a>
        <a href="https://www.instagram.com/p/De3eCd9xpZz/?igsh=abc">イベント投稿</a>
        <a href="https://www.instagram.com/m_childrenfes2026/">重複</a>
        """
        urls = extract_instagram_urls_from_html(html)
        self.assertEqual(
            urls,
            [
                "https://www.instagram.com/m_childrenfes2026/",
                "https://www.instagram.com/p/De3eCd9xpZz/",
            ],
        )

    def test_igoo_and_city_detail_parsers_extract_organizer_instagram_links(self) -> None:
        igoo_html = """
        <header><a href="https://www.instagram.com/igoo_maebashi/">igoo</a></header>
        <div class="evsingle_right">
          <table class="evst">
            <tr><th>内 容</th><td>親子向けイベントです。</td></tr>
          </table>
          <a class="sharebutton" href="https://www.instagram.com/m_childrenfes2026?utm_source=qr">Instagram</a>
        </div>
        """
        igoo_detail = parse_igoo_event_detail_html(igoo_html)
        self.assertEqual(
            igoo_detail.instagram_urls,
            ["https://www.instagram.com/m_childrenfes2026/"],
        )

        city_html = """
        <div class="event-summary"><dl><dt>会場</dt><dd>赤城山</dd></dl></div>
        <table class="table event-table">
          <tr><th>内容</th><td>雪まつり詳細：<a href="https://www.instagram.com/akagi_white_week/?hl=ja">Instagram</a></td></tr>
        </table>
        <div class="toiawase"><a href="https://www.instagram.com/ignored_footer/">フッター</a></div>
        """
        city_detail = parse_city_event_detail_html(city_html)
        self.assertEqual(
            city_detail.instagram_urls,
            ["https://www.instagram.com/akagi_white_week/"],
        )

    def test_facility_master_fallback_and_deduplicator_preservation(self) -> None:
        from src.models import RawEventRecord, SourceType
        from src.normalizers import deduplicate_and_merge_events

        jidoubunka = resolve_facility("前橋市児童文化センター")
        self.assertIsNotNone(jidoubunka)
        self.assertEqual(
            _build_related_links("https://www.city.maebashi.gunma.jp/example.html", None, jidoubunka),
            ["https://www.instagram.com/maebashi_jidoubunka_/"],
        )
        # HTML抽出済みリンクがある場合は施設マスター補完を重ねないこと
        self.assertEqual(
            _build_related_links(
                "https://www.city.maebashi.gunma.jp/example.html",
                ["https://www.instagram.com/custom_event_org/"],
                jidoubunka,
            ),
            ["https://www.instagram.com/custom_event_org/"],
        )

        # RawEventRecord.sub_source_urls が deduplicate_and_merge_events 後も保持されること
        raw = RawEventRecord(
            source_type=SourceType.IGOO,
            source_url="https://www.igoo.info/events/event/7770/",
            raw_title="まえばしこどもフェス2026",
            event_date=date(2026, 12, 14),
            raw_venue_name="前橋中央イベント広場",
            sub_source_urls=["https://www.instagram.com/m_childrenfes2026/"],
        )
        merged = deduplicate_and_merge_events([raw])
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0].sub_source_urls, ["https://www.instagram.com/m_childrenfes2026/"])


class TestPartialFailureEventPreservation(unittest.TestCase):
    def test_preserves_only_failed_source_events_within_window(self) -> None:
        from pathlib import Path
        import tempfile
        from src.export_events import export_live_events_json
        from src.collectors.common import LiveCollectionResult
        from src.models import RawEventRecord, SourceType

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            prev_path = tmp_dir / "prev_events.json"
            out_path = tmp_dir / "out_events.json"

            prev_payload = {
                "schemaVersion": 1,
                "events": [
                    {
                        "id": "prev-shakyo-in-window",
                        "facilityId": "shimokawabuchi_kominkan",
                        "dedupKey": "shimokawabuchi_kominkan:2026-12-24:1000:下川淵地区子育てサロン",
                        "title": "下川淵地区子育てサロン",
                        "summary": "前回取得済みの社協サロン",
                        "eventDate": "2026-12-24",
                        "startTime": "10:00",
                        "endTime": "11:30",
                        "venueName": "下川淵公民館",
                        "address": "前橋市鶴光路町701番地",
                        "minAgeMonths": 0,
                        "maxAgeMonths": 71,
                        "isAgeAmbiguous": False,
                        "targetAgeRawText": "未就学児",
                        "requiresReservation": None,
                        "tags": ["話す"],
                        "primarySourceUrl": "https://www.mae-shakyo.or.jp/kodomo/folder108/kosodate_salon.html",
                        "subSourceUrls": ["https://www.instagram.com/simokawafuchi_kosodatesalon/"],
                        "isCancelled": False,
                    },
                    {
                        "id": "prev-shakyo-expired",
                        "facilityId": "shimokawabuchi_kominkan",
                        "dedupKey": "shimokawabuchi_kominkan:2026-11-12:1000:下川淵地区子育てサロン",
                        "title": "下川淵地区子育てサロン（先月）",
                        "summary": "期間外の過去イベント",
                        "eventDate": "2026-11-12",
                        "startTime": "10:00",
                        "endTime": "11:30",
                        "venueName": "下川淵公民館",
                        "address": None,
                        "minAgeMonths": 0,
                        "maxAgeMonths": 71,
                        "isAgeAmbiguous": False,
                        "targetAgeRawText": "未就学児",
                        "requiresReservation": None,
                        "tags": ["話す"],
                        "primarySourceUrl": "https://www.mae-shakyo.or.jp/kodomo/folder108/kosodate_salon.html",
                        "subSourceUrls": [],
                        "isCancelled": False,
                    },
                    {
                        "id": "prev-igoo-should-be-replaced",
                        "facilityId": None,
                        "dedupKey": "old-igoo:2026-12-20:1000:old",
                        "title": "古いigooイベント",
                        "summary": "igooは今回成功するので古い方は引き継がない",
                        "eventDate": "2026-12-20",
                        "startTime": "10:00",
                        "endTime": "12:00",
                        "venueName": "前橋中央イベント広場",
                        "address": None,
                        "minAgeMonths": None,
                        "maxAgeMonths": None,
                        "isAgeAmbiguous": True,
                        "targetAgeRawText": "対象年齢表記なし",
                        "requiresReservation": None,
                        "tags": ["話す"],
                        "primarySourceUrl": "https://www.igoo.info/events/event/1/",
                        "subSourceUrls": [],
                        "isCancelled": False,
                    },
                    {
                        "id": "prev-city-kosodate-1",
                        "facilityId": None,
                        "dedupKey": "city-kosodate:2026-12-27:1000:workshop",
                        "title": "市カレンダー子育て講座",
                        "summary": "市イベントカレンダー由来だがURLは/kosodate_kyoiku/配下",
                        "eventDate": "2026-12-27",
                        "startTime": "10:00",
                        "endTime": "11:00",
                        "venueName": "前橋市児童文化センター",
                        "address": None,
                        "minAgeMonths": None,
                        "maxAgeMonths": None,
                        "isAgeAmbiguous": True,
                        "targetAgeRawText": "対象年齢表記なし",
                        "requiresReservation": None,
                        "tags": ["話す"],
                        "primarySourceUrl": "https://www.city.maebashi.gunma.jp/kosodate_kyoiku/12345.html",
                        "subSourceUrls": [],
                        "isCancelled": False,
                    },
                ],
            }
            prev_path.write_text(json.dumps(prev_payload, ensure_ascii=False), encoding="utf-8")

            fake_result = LiveCollectionResult(
                records=[
                    RawEventRecord(
                        source_type=SourceType.IGOO,
                        source_url="https://www.igoo.info/events/event/999/",
                        raw_title="新しいigooイベント",
                        event_date=date(2026, 12, 26),
                        raw_venue_name="前橋中央イベント広場",
                        raw_start_time="10:00",
                        raw_end_time="12:00",
                        raw_description="最新データ",
                    )
                ],
                source_counts={
                    "maebashi_city_hp": 0,
                    "maebashi_city_kosodate_updates": 0,
                    "kosodate_hiroba": 0,
                    "shakyo_kosodate_salon_pdf": 0,
                    "igoo": 1,
                },
                errors=[
                    "maebashi_city_hp: URLError: temporary timeout",
                    "shakyo_kosodate_salon_pdf: HTTPError: HTTP Error 403: Forbidden",
                ],
            )

            with patch("src.export_events.collect_all_live_events", return_value=fake_result):
                payload = export_live_events_json(
                    output_path=out_path,
                    reference_date=date(2026, 12, 25),
                    previous_events_path=prev_path,
                )

            titles = [e["title"] for e in payload["events"]]
            # 失敗した shakyo の対象期間内イベントは保持され、先月の期間外イベントは落ちること
            self.assertIn("下川淵地区子育てサロン", titles)
            self.assertNotIn("下川淵地区子育てサロン（先月）", titles)
            # 失敗した maebashi_city_hp 由来の /kosodate_kyoiku/ イベントも保持されること
            self.assertIn("市カレンダー子育て講座", titles)
            # 成功した igoo は最新へ差し替わり、古い方は引き継がれないこと
            self.assertIn("新しいigooイベント", titles)
            self.assertNotIn("古いigooイベント", titles)
            self.assertEqual(
                payload["preservedCounts"],
                {"shakyo_kosodate_salon_pdf": 1, "maebashi_city_hp": 1},
            )

    def test_http_get_retries_transient_503_but_does_not_retry_403(self) -> None:
        import urllib.error
        from src.collectors.common import _http_get_raw

        class _FakeResp:
            def __init__(self, body: bytes) -> None:
                self._body = body

            def read(self) -> bytes:
                return self._body

            def __enter__(self) -> "_FakeResp":
                return self

            def __exit__(self, *args: object) -> None:
                return None

        err_503 = urllib.error.HTTPError("https://example.com", 503, "Service Unavailable", {}, None)
        with patch("urllib.request.urlopen", side_effect=[err_503, _FakeResp(b"ok")]) as mock_open, \
             patch("src.collectors.common.time.sleep") as mock_sleep:
            body = _http_get_raw("https://example.com", accept="*/*", max_attempts=3, backoff_seconds=0.1)
        self.assertEqual(body, b"ok")
        self.assertEqual(mock_open.call_count, 2)
        self.assertEqual(mock_sleep.call_count, 1)

        err_403 = urllib.error.HTTPError("https://example.com", 403, "Forbidden", {}, None)
        with patch("urllib.request.urlopen", side_effect=err_403) as mock_open_403, \
             patch("src.collectors.common.time.sleep") as mock_sleep_403:
            with self.assertRaises(urllib.error.HTTPError):
                _http_get_raw("https://example.com", accept="*/*", max_attempts=3, backoff_seconds=0.1)
        self.assertEqual(mock_open_403.call_count, 1)
        self.assertEqual(mock_sleep_403.call_count, 0)



if __name__ == "__main__":
    unittest.main(verbosity=2)
