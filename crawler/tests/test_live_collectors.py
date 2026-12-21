"""
ライブコレクター（特に igoo 個別イベント詳細ページ抽出・時刻解析・PII除去）のユニットテスト
"""
from __future__ import annotations

from datetime import date
import os
import sys
import unittest

CRAWLER_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if CRAWLER_ROOT not in sys.path:
    sys.path.insert(0, CRAWLER_ROOT)

from src.live_collectors import (
    _build_igoo_summary,
    compute_month_window,
    parse_igoo_event_detail_html,
)
from src.scrapers.shakyo_scraper import extract_time_range


SAMPLE_IGOO_DETAIL_HTML_STANDARD = """
<div class="evsingle_right">
  <h3>まえばしこどもフェス2026</h3>
  <table class="evst">
    <tr><th>期 日</th><td>2026/12/12(土)</td></tr>
    <tr><th>会 場</th><td>前橋中央イベント広場</td></tr>
    <tr><th>時 間</th><td>12:00~17:00</td></tr>
    <tr><th>料 金</th><td>入場料無料(会場内、一部有料)</td></tr>
    <tr><th>申込・<br />受付方法</th><td>なし（会場へお越しください）</td></tr>
    <tr><th>内 容</th><td><p>こども縁日やキッズワークショップ、キッチンカーが大集合！</p><p>親子で一日中楽しめます。</p></td></tr>
    <tr><th>お問合せ先</th><td>事務局 メール: sample-private@example.com / TEL 027-000-0000</td></tr>
    <tr><th>主 催</th><td>実行委員会</td></tr>
    <tr><th>ＵＲＬ</th><td><a href="https://www.city.maebashi.gunma.jp/example/123.html">公式サイト</a></td></tr>
  </table>
</div>
"""

SAMPLE_IGOO_DETAIL_HTML_MULTI_TIME = """
<table class="evst">
  <tr><th>時 間</th><td>作品展示・体験・販売コーナー：10時から16時<br />ステージ発表：12時30分から16時（予定）</td></tr>
  <tr><th>料 金</th><td>無料</td></tr>
  <tr><th>申込・<br />受付方法</th><td>自由参加</td></tr>
  <tr><th>内 容</th><td><p>楽器演奏、合唱、ダンス発表、消防キーホルダー作成など。</p></td></tr>
</table>
"""

SAMPLE_IGOO_DETAIL_HTML_WITH_PII_IN_REGISTRATION = """
<table class="evst">
  <tr><th>時 間</th><td>14:00開場 14:30開演</td></tr>
  <tr><th>料 金</th><td>1,000円</td></tr>
  <tr><th>申込・<br />受付方法</th><td>事前申込（要予約）・Eメール: secret-contact@example.org ・電話: 090-1234-5678</td></tr>
  <tr><th>内 容</th><td><p>家族で楽しむクリスマスコンサート。お問合せは private@example.net まで。</p></td></tr>
</table>
"""


class TestTimeRangeExtraction(unittest.TestCase):
    def test_various_time_range_formats(self) -> None:
        self.assertEqual(extract_time_range("12:00~17:00"), ("12:00", "17:00"))
        self.assertEqual(extract_time_range("16:00〜21:00"), ("16:00", "21:00"))
        self.assertEqual(extract_time_range("10時から16時"), ("10:00", "16:00"))
        # 「から」区切りで終了側だけ「半」がある場合に開始側が30分にならないこと
        self.assertEqual(extract_time_range("10時から16時半"), ("10:00", "16:30"))
        self.assertEqual(extract_time_range("10時半から16時"), ("10:30", "16:00"))
        self.assertEqual(extract_time_range("14:00開場 14:30開演"), ("14:00", None))
        self.assertEqual(extract_time_range("午前10時〜"), ("10:00", None))


class TestIgooDetailParser(unittest.TestCase):
    def test_standard_evst_table_extraction(self) -> None:
        detail = parse_igoo_event_detail_html(SAMPLE_IGOO_DETAIL_HTML_STANDARD)
        self.assertEqual(detail.start_time, "12:00")
        self.assertEqual(detail.end_time, "17:00")
        self.assertEqual(detail.venue_text, "前橋中央イベント広場")
        self.assertEqual(detail.fee_text, "入場料無料(会場内、一部有料)")
        self.assertEqual(detail.requires_reservation, False)
        self.assertIn("こども縁日", detail.content_text)
        self.assertEqual(
            detail.official_url,
            "https://www.city.maebashi.gunma.jp/example/123.html",
        )
        # お問合せ先のメールアドレス・電話番号は一切含まれないこと
        summary = _build_igoo_summary(detail, ["遊ぶ"], "前橋中央イベント広場")
        self.assertNotIn("sample-private@example.com", summary)
        self.assertNotIn("027-000-0000", summary)
        self.assertIn("料金: 入場料無料", summary)
        self.assertIn("申込・受付: なし", summary)
        # 単純な「12:00~17:00」は日時欄と重複するため summary には重複出力しないこと
        self.assertNotIn("時間: 12:00", summary)

    def test_multi_slot_time_preserved_in_summary(self) -> None:
        detail = parse_igoo_event_detail_html(SAMPLE_IGOO_DETAIL_HTML_MULTI_TIME)
        self.assertEqual(detail.start_time, "10:00")
        self.assertEqual(detail.end_time, "16:00")
        self.assertEqual(detail.requires_reservation, False)

        summary = _build_igoo_summary(detail, ["観る", "遊ぶ"], "ミヤケン元気21")
        self.assertIn("時間: 作品展示・体験・販売コーナー：10時から16時", summary)
        self.assertIn("ステージ発表：12時30分から16時", summary)

    def test_pii_scrubbed_from_content_and_registration(self) -> None:
        detail = parse_igoo_event_detail_html(SAMPLE_IGOO_DETAIL_HTML_WITH_PII_IN_REGISTRATION)
        self.assertEqual(detail.start_time, "14:00")
        self.assertIsNone(detail.end_time)
        self.assertEqual(detail.requires_reservation, True)

        summary = _build_igoo_summary(detail, ["聴く"], "つどにわホール")
        self.assertNotIn("@", summary)
        self.assertNotIn("090-1234-5678", summary)
        self.assertIn("時間: 14:00開場 14:30開演", summary)
        self.assertIn("事前申込（要予約）", summary)

    def test_fallback_summary_when_detail_is_none(self) -> None:
        summary = _build_igoo_summary(None, ["遊ぶ", "食べる"], "前橋中央イベント広場")
        self.assertIn("カテゴリ: 遊ぶ・食べる", summary)
        self.assertIn("会場: 前橋中央イベント広場", summary)


class TestMonthWindowCalculation(unittest.TestCase):
    def test_default_four_month_window_spans_first_to_last_day(self) -> None:
        # 2026年12月21日基準 → 2026-12-01 〜 2027-03-31（年跨ぎ）
        self.assertEqual(
            compute_month_window(date(2026, 12, 21)),
            (date(2026, 12, 1), date(2027, 3, 31)),
        )
        # 平年の2月末（28日）
        self.assertEqual(
            compute_month_window(date(2026, 11, 30)),
            (date(2026, 11, 1), date(2027, 2, 28)),
        )
        # うるう年の2月末（29日）
        self.assertEqual(
            compute_month_window(date(2027, 11, 15)),
            (date(2027, 11, 1), date(2028, 2, 29)),
        )
        # 過去月指定も可能
        self.assertEqual(
            compute_month_window(date(2026, 1, 10), past_months=1, future_months=3),
            (date(2025, 12, 1), date(2026, 4, 30)),
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
