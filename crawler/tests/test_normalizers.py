"""
正規化・5タグ分類・月齢マッチング・定期スケジュール展開・2段階ハイブリッド名寄せのユニットテスト
"""
from __future__ import annotations

from datetime import date, time
import os
import sys
import unittest

CRAWLER_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if CRAWLER_ROOT not in sys.path:
    sys.path.insert(0, CRAWLER_ROOT)

from src.facilities import resolve_facility
from src.models import EventTag, RawEventRecord, SourceType
from src.normalizers import (
    calculate_age_months,
    classify_tags,
    deduplicate_and_merge_events,
    expand_schedule_rule,
    match_event_for_children,
    normalize_record,
    normalize_target_age,
)


ALLOWED_FIVE_TAGS = {"動く", "作る", "聴く", "見る", "話す"}


class TestFiveTagConstraint(unittest.TestCase):
    """仕様①（タグ5種制限：『動く』『作る』『聴く』『見る』『話す』）の検証"""

    def test_specific_keyword_to_tag_classifications(self) -> None:
        """体操/ヨガ→動く、工作/手形アート→作る、リトミック/おはなし会→聴く、プラネタリウム/人形劇→見る、サロン/身体測定/育児相談→話す"""
        self.assertIn(EventTag.MOVE, classify_tags("親子ふれあい体操教室"))
        self.assertIn(EventTag.MOVE, classify_tags("産後ママのためのベビーヨガ＆ストレッチ"))

        self.assertIn(EventTag.MAKE, classify_tags("牛乳パックでびっくり箱工作"))
        self.assertIn(EventTag.MAKE, classify_tags("ハーフバースデー記念 手形アート・足形スタンプ"))

        self.assertIn(EventTag.LISTEN, classify_tags("ピアノとあそぼう！0歳からのリトミック"))
        self.assertIn(EventTag.LISTEN, classify_tags("11月のおはなし会と絵本の読み聞かせ"))

        self.assertIn(EventTag.WATCH, classify_tags("こどもの日プラネタリウム特別投影"))
        self.assertIn(EventTag.WATCH, classify_tags("劇団ポポロの人形劇＆パネルシアター"))

        self.assertIn(EventTag.TALK, classify_tags("子育てサロン「さくらんぼ」"))
        self.assertIn(EventTag.TALK, classify_tags("のびのび身体測定の日"))
        self.assertIn(EventTag.TALK, classify_tags("保健師・栄養士による育児相談・栄養相談"))

        for title in (
            "親子ふれあい体操教室",
            "牛乳パックでびっくり箱工作",
            "11月のおはなし会と絵本の読み聞かせ",
            "こどもの日プラネタリウム特別投影",
            "子育てサロン「さくらんぼ」",
        ):
            tags = classify_tags(title)
            self.assertTrue(1 <= len(tags) <= 3)
            for t in tags:
                self.assertIn(t.value, ALLOWED_FIVE_TAGS)
                self.assertNotIn("・", t.value)

    def test_fallback_tag_never_empty(self) -> None:
        """キーワードが一切含まれない未知のタイトルでも空リストにならずデフォルトタグが付与されること"""
        tags = classify_tags("特別企画デー", "")
        self.assertEqual(len(tags), 1)
        self.assertIn(tags[0].value, ALLOWED_FIVE_TAGS)


class TestAgeNormalizationAndMatching(unittest.TestCase):
    """仕様②（開催日時点の月齢フィルタ・マイルストーン正規化・年齢不明確イベント制御）の検証"""

    def test_age_calculation_and_sibling_matching_at_event_date(self) -> None:
        """開催日時点での月齢で対象判定され、兄弟姉妹のうち対象の子どものラベル名リストが返ること"""
        event_date = date(2026, 11, 15)
        first_child = ("第一子", date(2023, 5, 15))  # 42ヶ月
        second_child = ("第二子", date(2026, 5, 15))  # 6ヶ月
        children = [first_child, second_child]

        self.assertEqual(calculate_age_months(first_child[1], event_date), 42)
        self.assertEqual(calculate_age_months(second_child[1], event_date), 6)
        self.assertEqual(calculate_age_months(date(2026, 5, 16), event_date), 5)

        baby_event = normalize_record(
            RawEventRecord(
                source_type=SourceType.MAEBASHI_CITY_HP,
                source_url="https://example.org/baby",
                raw_title="ベビーマッサージ教室",
                event_date=event_date,
                raw_venue_name="前橋市子育てひろば",
                raw_target_age="生後2ヶ月〜1歳未満",
            )
        )
        self.assertEqual((baby_event.min_age_months, baby_event.max_age_months), (2, 11))
        self.assertEqual(match_event_for_children(baby_event, children, include_ambiguous=False), (True, ["第二子"]))

        preschool_event = normalize_record(
            RawEventRecord(
                source_type=SourceType.MAEBASHI_CITY_HP,
                source_url="https://example.org/all",
                raw_title="おはなし会",
                event_date=event_date,
                raw_venue_name="日吉児童館",
                raw_target_age="0歳〜未就学児",
            )
        )
        self.assertEqual((preschool_event.min_age_months, preschool_event.max_age_months), (0, 71))
        self.assertEqual(
            match_event_for_children(preschool_event, children, include_ambiguous=False),
            (True, ["第一子", "第二子"]),
        )

        older_event = normalize_record(
            RawEventRecord(
                source_type=SourceType.MAEBASHI_CITY_HP,
                source_url="https://example.org/craft",
                raw_title="わくわく工作教室",
                event_date=event_date,
                raw_venue_name="朝倉児童館",
                raw_target_age="3歳〜5歳",
            )
        )
        self.assertEqual(match_event_for_children(older_event, children, include_ambiguous=False), (True, ["第一子"]))

        elem_event = normalize_record(
            RawEventRecord(
                source_type=SourceType.MAEBASHI_CITY_HP,
                source_url="https://example.org/elem",
                raw_title="小学生プログラミング体験",
                event_date=event_date,
                raw_venue_name="前橋市児童文化センター",
                raw_target_age="小学生",
            )
        )
        self.assertEqual(match_event_for_children(elem_event, children, include_ambiguous=False), (False, []))

    def test_ambiguous_age_toggle_behavior(self) -> None:
        """is_age_ambiguous=True のイベントが include_ambiguous=True で取得され、False で除外されること"""
        amb_event = normalize_record(
            RawEventRecord(
                source_type=SourceType.IGOO,
                source_url="https://www.igoo.info/events/marche",
                raw_title="まえばし親子マルシェ",
                event_date=date(2026, 11, 16),
                raw_venue_name="前橋中央イベント広場",
                raw_target_age="どなたでも（関心のある方）",
            )
        )
        self.assertTrue(amb_event.is_age_ambiguous)
        self.assertIsNone(amb_event.min_age_months)
        self.assertIsNone(amb_event.max_age_months)

        children = [("第一子", date(2024, 5, 1))]
        self.assertEqual(match_event_for_children(amb_event, children, include_ambiguous=True), (True, ["第一子"]))
        self.assertEqual(match_event_for_children(amb_event, children, include_ambiguous=False), (False, []))

    def test_milestone_age_normalization(self) -> None:
        """『首すわり〜よちよち歩き』『腰すわり〜2歳未満』等のマイルストーン表記が正確な月齢に変換されること"""
        r1 = normalize_target_age("首すわり〜よちよち歩き")
        self.assertFalse(r1.is_age_ambiguous)
        self.assertEqual((r1.min_age_months, r1.max_age_months), (4, 12))

        r2 = normalize_target_age("腰すわり〜2歳未満")
        self.assertFalse(r2.is_age_ambiguous)
        self.assertEqual((r2.min_age_months, r2.max_age_months), (7, 23))


class TestScheduleRuleExpansion(unittest.TestCase):
    """仕様③（定期開催ルール展開ロジック）の検証"""

    def test_schedule_rule_expansions(self) -> None:
        self.assertEqual(
            expand_schedule_rule("毎月第3水曜日 10:00～11:30", 2026, 11),
            [(date(2026, 11, 18), "10:00", "11:30")],
        )
        self.assertEqual(
            expand_schedule_rule("第2・第4土曜日 9:30〜11:00", 2026, 11),
            [
                (date(2026, 11, 14), "09:30", "11:00"),
                (date(2026, 11, 28), "09:30", "11:00"),
            ],
        )
        self.assertEqual(
            expand_schedule_rule("最終金曜日 10:00〜11:30", 2026, 11),
            [(date(2026, 11, 27), "10:00", "11:30")],
        )
        self.assertEqual(
            expand_schedule_rule("最終金曜日 10:00〜11:30", 2026, 5),
            [(date(2026, 5, 29), "10:00", "11:30")],
        )
        self.assertEqual(
            expand_schedule_rule("偶数月第2木曜日 10:00〜11:00", 2026, 10),
            [(date(2026, 10, 8), "10:00", "11:00")],
        )
        self.assertEqual(expand_schedule_rule("偶数月第2木曜日 10:00〜11:00", 2026, 11), [])


class TestHybridDeduplication(unittest.TestCase):
    """仕様④（2段階ハイブリッド名寄せの正例・負例テスト）の検証"""

    def test_positive_merge_across_three_sources_with_variations_and_cancellation(self) -> None:
        ev_date = date(2026, 11, 15)
        url_igoo = "https://www.igoo.info/events/jidoubunka-ohanashi-1115/"
        url_hp = "https://www.city.maebashi.gunma.jp/soshiki/kyoiku/jidobunka/30678.html"
        url_ig = "https://www.instagram.com/p/C_jidoubunka_nov15/"

        rec_igoo = RawEventRecord(
            source_type=SourceType.IGOO,
            source_url=url_igoo,
            raw_title="児童文化センター おはなし会と絵本の読み聞かせ",
            event_date=ev_date,
            raw_venue_name="児童文化センター こども科学館",
            raw_start_time="10:30",
            raw_end_time=None,
            raw_description="週末の親子向け読み聞かせイベントです。",
            raw_target_age="どなたでも",
            raw_categories=["読み聞かせ", "キッズ"],
            is_cancelled=False,
        )
        rec_city_hp = RawEventRecord(
            source_type=SourceType.MAEBASHI_CITY_HP,
            source_url=url_hp,
            raw_title="【前橋市児童文化センター】11月のおはなし会（予約不要）",
            event_date=ev_date,
            raw_venue_name="前橋市児童文化センター",
            raw_start_time="10:30",
            raw_end_time="11:15",
            raw_description="季節の大型絵本や紙芝居を楽しむおはなし会です。当日直接会場へお越しください。",
            raw_target_age="0歳〜未就学児と保護者",
            raw_categories=["前橋市公式"],
            requires_reservation=False,
            is_cancelled=False,
        )
        ig_facility = resolve_facility("", instagram_username="@maebashi_jidoubunka")
        self.assertIsNotNone(ig_facility)
        rec_instagram = RawEventRecord(
            source_type=SourceType.INSTAGRAM,
            source_url=url_ig,
            raw_title="おはなし会♪【本日は中止となりました】",
            event_date=ev_date,
            raw_venue_name="前橋児童文化センター",
            raw_start_time="10:30",
            raw_end_time="11:15",
            raw_description="※スタッフ体調不良のため、本日11/15のおはなし会は開催中止となりました。",
            raw_target_age="乳幼児親子",
            raw_categories=["Instagram"],
            is_cancelled=True,
            facility_hint_id=ig_facility.id if ig_facility else None,
        )

        merged = deduplicate_and_merge_events([rec_igoo, rec_city_hp, rec_instagram])
        self.assertEqual(len(merged), 1)
        ev = merged[0]
        self.assertEqual(ev.facility_id, "jidoubunka")
        self.assertEqual(ev.venue_name, "前橋市児童文化センター")
        self.assertEqual(ev.primary_source_url, url_hp)
        self.assertCountEqual(ev.sub_source_urls, [url_igoo, url_ig])
        self.assertTrue(ev.is_cancelled)
        self.assertFalse(ev.is_age_ambiguous)
        self.assertEqual((ev.min_age_months, ev.max_age_months), (0, 71))
        self.assertEqual((ev.start_time, ev.end_time), (time(10, 30), time(11, 15)))
        self.assertEqual(ev.requires_reservation, False)

    def test_negative_morning_and_afternoon_sessions_never_merged(self) -> None:
        ev_date = date(2026, 11, 20)
        morning_record = RawEventRecord(
            source_type=SourceType.MAEBASHI_CITY_HP,
            source_url="https://www.city.maebashi.gunma.jp/event/morning",
            raw_title="わくわくリトミック教室（午前の部）",
            event_date=ev_date,
            raw_venue_name="前橋市子育てひろば",
            raw_start_time="10:00",
            raw_end_time="11:00",
            raw_description="午前開催の親子リトミックです。",
            raw_target_age="0歳〜2歳",
        )
        afternoon_record = RawEventRecord(
            source_type=SourceType.MAEBASHI_CITY_HP,
            source_url="https://www.city.maebashi.gunma.jp/event/afternoon",
            raw_title="わくわくリトミック教室（午後の部）",
            event_date=ev_date,
            raw_venue_name="元気21 3階子育てひろば",
            raw_start_time="14:00",
            raw_end_time="15:00",
            raw_description="午後開催の親子リトミックです。",
            raw_target_age="1歳〜3歳",
        )

        merged = deduplicate_and_merge_events([morning_record, afternoon_record])
        self.assertEqual(len(merged), 2)
        self.assertEqual(merged[0].start_time, time(10, 0))
        self.assertEqual(merged[1].start_time, time(14, 0))
        self.assertNotEqual(merged[0].dedup_key, merged[1].dedup_key)

    def test_negative_am_pm_in_title_without_explicit_time_never_merged(self) -> None:
        ev_date = date(2026, 11, 22)
        am_no_time = RawEventRecord(
            source_type=SourceType.MAEBASHI_CITY_HP,
            source_url="https://example.org/am",
            raw_title="プラネタリウム投影（午前）",
            event_date=ev_date,
            raw_venue_name="前橋市児童文化センター",
            raw_start_time=None,
        )
        pm_no_time = RawEventRecord(
            source_type=SourceType.MAEBASHI_CITY_HP,
            source_url="https://example.org/pm",
            raw_title="プラネタリウム投影（午後）",
            event_date=ev_date,
            raw_venue_name="前橋市児童文化センター",
            raw_start_time=None,
        )
        merged = deduplicate_and_merge_events([am_no_time, pm_no_time])
        self.assertEqual(len(merged), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
