"""
igoo（イベント詳細HTML抽出・時刻解析・PII除去）のユニットテスト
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

from src.collectors.igoo import (
    _build_igoo_summary,
    is_child_friendly_event,
    parse_igoo_event_detail_html,
)
from src.normalizers.schedule_parser import extract_time_range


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
        # 「正午」表記の対応（前橋市公式イベントページで頻出）
        self.assertEqual(extract_time_range("午前10時から正午"), ("10:00", "12:00"))
        self.assertEqual(extract_time_range("1月16日(土曜日)午前10時から正午まで"), ("10:00", "12:00"))
        # 「2時間30分」のような所要時間は時刻として誤認しないこと
        self.assertEqual(extract_time_range("全体で5.7km、2時間30分程度のコースです。"), (None, None))
        self.assertEqual(extract_time_range("2時間30分程度。午前9時集合出発"), ("09:00", None))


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

    def test_igoo_adult_event_exclusion_and_child_friendly_inclusion(self) -> None:
        self.assertFalse(
            is_child_friendly_event(
                "前橋まちなか地酒とクラフトビール飲み放題ナイト",
                "県内の酒蔵が集結する20歳以上限定のイベント",
                ["グルメ", "お酒"],
            )
        )
        self.assertFalse(
            is_child_friendly_event(
                "第15回 まえばし街コン＆恋活パーティー in 中央通り",
                "素敵な出会いを応援する独身限定イベント",
                ["街コン", "婚活"],
            )
        )
        self.assertFalse(
            is_child_friendly_event(
                "経営者・個人事業主向け 異業種交流会＆経営戦略セミナー",
                "法人向けの名刺交換会と不動産投資セミナーです",
                ["ビジネスセミナー"],
            )
        )
        self.assertTrue(
            is_child_friendly_event(
                "まえばし親子マルシェ＆キッズワークショップ",
                "手形アートや木工工作など子どもと楽しめる体験ブースが多数出店",
                ["マルシェ", "親子イベント"],
            )
        )
        self.assertTrue(
            is_child_friendly_event(
                "前橋公園 青空おはなし会＆シャボン玉あそび",
                "乳幼児から小学生まで家族で楽しめる絵本の読み聞かせ",
                ["キッズ", "外遊び"],
            )
        )

    def test_igoo_filter_requires_content_relevance_not_just_venue_name(self) -> None:
        self.assertFalse(
            is_child_friendly_event(
                title="出張カキ小屋 牡蠣奉行 炭火で食べる海鮮ＢＢＱ！ 前橋に参上！！",
                description="会場: 前橋中央イベント広場北側 炭火焼きガキの販売 有料",
                categories=["買う", "食べる"],
            )
        )
        self.assertFalse(
            is_child_friendly_event(
                title="風街夕やけマルシェ・「忘年会」in 中央通り",
                description="今年の締めくくりは商店街で乾杯！おいしい料理とお酒を囲む大忘年会",
                categories=["食べる"],
            )
        )
        self.assertTrue(
            is_child_friendly_event(
                title="まえばしこどもフェス2026",
                description="会場: 前橋中央イベント広場 こども縁日やキッズワークショップが大集合！",
                categories=["遊ぶ"],
            )
        )



if __name__ == "__main__":
    unittest.main(verbosity=2)
