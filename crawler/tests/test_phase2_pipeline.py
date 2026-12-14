"""
前橋市子育てイベント収集・AI構造化・5タグ分類・名寄せパイプライン
Phase 2 包括的QA・自動テストスイート (`unittest`)

検証対象:
1. 4大情報源（前橋市公式HP / 社協子育てサロン / まえばしigoo / 公式Instagram）の一括収集・パイプライン結合
2. 仕様①: タグ5種制限（`{"動く", "作る", "聴く", "見る", "話す"}` の部分集合、中黒つき旧タグ・空リストゼロ、代表イベントの分類精度）
3. 仕様②: 子どものラベル名バリデーション（デフォルトラベル・6文字制限）＆開催日時点の月齢フィルタ・年齢不明イベントのON/OFF制御
4. 仕様③: 社協「第○何曜日」展開ロジック（毎月第3水曜・第2/第4土曜・最終金曜・偶数月第2木曜）＆ igoo 大人向けイベント除外フィルタ
5. 仕様④: 2段階ハイブリッド名寄せ（正例：表記ゆれ3ソース統合・sub_source_urls保持・中止フラグ伝播 / 負例：同日・同会場の午前の部・午後の部などの非統合保証）
"""
from __future__ import annotations

from datetime import date, time
import os
import sys
import unittest

# crawler ルートを sys.path に追加
CRAWLER_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if CRAWLER_ROOT not in sys.path:
    sys.path.insert(0, CRAWLER_ROOT)

from src.facilities import resolve_facility
from src.models import EventTag, NormalizedEvent, RawEventRecord, SourceType
from src.normalizers import (
    calculate_age_months,
    classify_tags,
    deduplicate_and_merge_events,
    match_event_for_children,
    normalize_record,
    normalize_target_age,
)
from src.pipeline import ChildProfile, MaebashiEventPipeline, format_events_as_json
from src.scrapers import (
    CityHpAndInstagramExtractor,
    IgooScraper,
    ShakyoScraper,
    expand_schedule_rule,
    extract_pdf_links_from_html,
    is_child_friendly_event,
    SAMPLE_CITY_HP_HTML,
)


ALLOWED_FIVE_TAGS = {"動く", "作る", "聴く", "見る", "話す"}


class TestPhase2PipelineIntegration(unittest.TestCase):
    """1. 4大情報源の収集とパイプライン全体の結合テスト"""

    def setUp(self) -> None:
        self.pipeline = MaebashiEventPipeline()

    def test_four_sources_collected_in_pipeline(self) -> None:
        """4大情報源（前橋市HP、社協、igoo、Instagram）すべてが一括収集されること"""
        raw_records = self.pipeline.collect_raw_events(year=2026, month=11, use_live_network=False)
        self.assertGreater(len(raw_records), 10)

        source_types = {r.source_type for r in raw_records}
        self.assertIn(SourceType.MAEBASHI_CITY_HP, source_types)
        self.assertIn(SourceType.MAEBASHI_SHAKYO, source_types)
        self.assertIn(SourceType.IGOO, source_types)
        self.assertIn(SourceType.INSTAGRAM, source_types)

    def test_city_hp_and_instagram_seed_records_and_pdf_links(self) -> None:
        """CityHpAndInstagramExtractor.get_seed_records(year, month) とPDFリンク抽出が正常動作すること"""
        extractor = CityHpAndInstagramExtractor(use_gemini=False)
        seeds = extractor.get_seed_records(year=2026, month=11)
        self.assertTrue(any(r.source_type == SourceType.MAEBASHI_CITY_HP for r in seeds))
        self.assertTrue(any(r.source_type == SourceType.INSTAGRAM for r in seeds))
        for r in seeds:
            self.assertEqual(r.event_date.year, 2026)
            self.assertEqual(r.event_date.month, 11)

        pdf_links = extract_pdf_links_from_html(SAMPLE_CITY_HP_HTML)
        self.assertEqual(len(pdf_links), 3)
        self.assertTrue(all(link.endswith(".pdf") for link in pdf_links))
        self.assertEqual(pdf_links[0].facility_hint_id, "hiyoshi_jidoukan")

    def test_pipeline_end_to_end_and_json_serialization(self) -> None:
        """パイプライン全体の run() 実行と JSON シリアライズがエラーなく完了すること"""
        children = [
            ChildProfile(label=ChildProfile.default_label(1), birth_date=date(2023, 6, 15)),
            ChildProfile(label=ChildProfile.default_label(2), birth_date=date(2026, 4, 10)),
        ]
        items = self.pipeline.run(
            year=2026,
            month=11,
            children=children,
            include_ambiguous_age=True,
            use_live_network=False,
        )
        self.assertGreater(len(items), 0)
        json_str = format_events_as_json(items)
        self.assertIn('"tags":', json_str)
        self.assertIn('"matched_child_labels":', json_str)


class TestSpec1FiveTagConstraint(unittest.TestCase):
    """2. 仕様①（タグ5種制限：『動く』『作る』『聴く』『見る』『話す』）の厳格検証"""

    def test_all_pipeline_events_strictly_obey_five_tags(self) -> None:
        """全イベントの tags が5種類の単一単語の部分集合であり、中黒（・）や空リストが1件も存在しないこと"""
        pipeline = MaebashiEventPipeline()
        items = pipeline.run(year=2026, month=10, children=None, include_ambiguous_age=True)
        self.assertGreater(len(items), 0)

        for item in items:
            ev = item.event
            self.assertTrue(len(ev.tags) >= 1, f"Empty tags on event: {ev.title}")
            self.assertTrue(len(ev.tags) <= 3, f"Too many tags on event: {ev.title}")
            for t in ev.tags:
                tag_str = t.value if isinstance(t, EventTag) else str(t)
                self.assertIn(tag_str, ALLOWED_FIVE_TAGS, f"Disallowed tag '{tag_str}' on {ev.title}")
                self.assertNotIn("・", tag_str, f"Old compound tag with nakaguro found: {tag_str}")

    def test_specific_keyword_to_tag_classifications(self) -> None:
        """体操/ヨガ→動く、工作/手形アート→作る、リトミック/おはなし会→聴く、プラネタリウム/人形劇→見る、サロン/身体測定/育児相談→話す"""
        # 体操 / ヨガ -> 動く
        self.assertIn(EventTag.MOVE, classify_tags("親子ふれあい体操教室"))
        self.assertIn(EventTag.MOVE, classify_tags("産後ママのためのベビーヨガ＆ストレッチ"))

        # 工作 / 手形アート -> 作る
        self.assertIn(EventTag.MAKE, classify_tags("牛乳パックでびっくり箱工作"))
        self.assertIn(EventTag.MAKE, classify_tags("ハーフバースデー記念 手形アート・足形スタンプ"))

        # リトミック / おはなし会 -> 聴く
        self.assertIn(EventTag.LISTEN, classify_tags("ピアノとあそぼう！0歳からのリトミック"))
        self.assertIn(EventTag.LISTEN, classify_tags("11月のおはなし会と絵本の読み聞かせ"))

        # プラネタリウム / 人形劇 -> 見る
        self.assertIn(EventTag.WATCH, classify_tags("こどもの日プラネタリウム特別投影"))
        self.assertIn(EventTag.WATCH, classify_tags("劇団ポポロの人形劇＆パネルシアター"))

        # サロン / 身体測定 / 育児相談 -> 話す
        self.assertIn(EventTag.TALK, classify_tags("子育てサロン「さくらんぼ」"))
        self.assertIn(EventTag.TALK, classify_tags("のびのび身体測定の日"))
        self.assertIn(EventTag.TALK, classify_tags("保健師・栄養士による育児相談・栄養相談"))

    def test_fallback_tag_never_empty(self) -> None:
        """キーワードが一切含まれない未知のタイトルでも空リストにならずデフォルトタグが付与されること"""
        tags = classify_tags("特別企画デー", "")
        self.assertEqual(len(tags), 1)
        self.assertIn(tags[0].value, ALLOWED_FIVE_TAGS)


class TestSpec2ChildLabelsAndAgeFilter(unittest.TestCase):
    """3. 仕様②（子どものラベル名＆開催日時点の月齢フィルタ）の検証"""

    def test_default_labels(self) -> None:
        """ChildProfile.default_label(1) が '第一子'、default_label(2) が '第二子' になること"""
        self.assertEqual(ChildProfile.default_label(1), "第一子")
        self.assertEqual(ChildProfile.default_label(2), "第二子")
        self.assertEqual(ChildProfile.default_label(3), "第三子")

    def test_child_label_length_validation(self) -> None:
        """6文字以内はOK、7文字以上や空文字・空白のみは ValueError になること"""
        valid_labels = ["たろうくん", "第一子", "長男", "あいうえおか"]  # 6文字まで
        for lbl in valid_labels:
            profile = ChildProfile(label=lbl, birth_date=date(2025, 1, 1))
            self.assertEqual(profile.label, lbl)

        invalid_labels = ["あいうえおかき", "1234567", "", "   "]  # 7文字以上・空文字
        for bad_lbl in invalid_labels:
            with self.assertRaises(ValueError, msg=f"Expected ValueError for label='{bad_lbl}'"):
                ChildProfile(label=bad_lbl, birth_date=date(2025, 1, 1))

    def test_age_calculation_and_sibling_matching_at_event_date(self) -> None:
        """開催日時点での月齢で対象判定され、兄弟姉妹のうち対象の子どものラベル名リストが返ること"""
        event_date = date(2026, 11, 15)
        # 第一子: 2023-05-15 生まれ -> 2026-11-15 時点で 42ヶ月 (3歳6ヶ月)
        first_child = ("第一子", date(2023, 5, 15))
        # 第二子: 2026-05-15 生まれ -> 2026-11-15 時点で 6ヶ月 (0歳6ヶ月)
        second_child = ("第二子", date(2026, 5, 15))
        children = [first_child, second_child]

        self.assertEqual(calculate_age_months(first_child[1], event_date), 42)
        self.assertEqual(calculate_age_months(second_child[1], event_date), 6)
        # 誕生日の前日なら1ヶ月少ないことを確認
        self.assertEqual(calculate_age_months(date(2026, 5, 16), event_date), 5)

        # ケースA: 0歳児向けイベント (生後2ヶ月〜1歳未満 = 2〜11ヶ月) -> ["第二子"] のみマッチ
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
        self.assertEqual(baby_event.min_age_months, 2)
        self.assertEqual(baby_event.max_age_months, 11)
        ok_a, labels_a = match_event_for_children(baby_event, children, include_ambiguous=False)
        self.assertTrue(ok_a)
        self.assertEqual(labels_a, ["第二子"])

        # ケースB: 未就学児向けイベント (0歳〜未就学児 = 0〜71ヶ月) -> ["第一子", "第二子"] 両方マッチ
        all_preschool_event = normalize_record(
            RawEventRecord(
                source_type=SourceType.MAEBASHI_CITY_HP,
                source_url="https://example.org/all",
                raw_title="おはなし会",
                event_date=event_date,
                raw_venue_name="日吉児童館",
                raw_target_age="0歳〜未就学児",
            )
        )
        self.assertEqual(all_preschool_event.min_age_months, 0)
        self.assertEqual(all_preschool_event.max_age_months, 71)
        ok_b, labels_b = match_event_for_children(all_preschool_event, children, include_ambiguous=False)
        self.assertTrue(ok_b)
        self.assertEqual(labels_b, ["第一子", "第二子"])

        # ケースC: 幼児（年少〜年長 = 36〜71ヶ月）向け工作 -> ["第一子"] のみマッチ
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
        ok_c, labels_c = match_event_for_children(older_event, children, include_ambiguous=False)
        self.assertTrue(ok_c)
        self.assertEqual(labels_c, ["第一子"])

        # ケースD: 小学生限定 (72〜143ヶ月) -> どちらも対象外 (False, [])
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
        ok_d, labels_d = match_event_for_children(elem_event, children, include_ambiguous=False)
        self.assertFalse(ok_d)
        self.assertEqual(labels_d, [])

    def test_ambiguous_age_toggle_behavior(self) -> None:
        """is_age_ambiguous=True のイベントが include_ambiguous_age=True で取得され、False で除外されること"""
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
        show_when_true, labels_true = match_event_for_children(
            amb_event, children, include_ambiguous=True
        )
        self.assertTrue(show_when_true)
        self.assertEqual(labels_true, ["第一子"])

        show_when_false, labels_false = match_event_for_children(
            amb_event, children, include_ambiguous=False
        )
        self.assertFalse(show_when_false)
        self.assertEqual(labels_false, [])

        # パイプライン全体でも include_ambiguous_age の切り替えで件数が変化することを確認
        pipeline = MaebashiEventPipeline()
        child_profiles = [ChildProfile(label="第一子", birth_date=date(2024, 5, 1))]
        res_with_amb = pipeline.run(
            year=2026, month=11, children=child_profiles, include_ambiguous_age=True
        )
        res_without_amb = pipeline.run(
            year=2026, month=11, children=child_profiles, include_ambiguous_age=False
        )
        self.assertTrue(any(item.event.is_age_ambiguous for item in res_with_amb))
        self.assertTrue(all(not item.event.is_age_ambiguous for item in res_without_amb))
        self.assertGreater(len(res_with_amb), len(res_without_amb))

    def test_milestone_age_normalization(self) -> None:
        """『首すわり〜よちよち歩き』『ハイハイ〜1歳半』等のマイルストーン表記が正確な月齢に変換されること"""
        r1 = normalize_target_age("首すわり〜よちよち歩き")
        self.assertFalse(r1.is_age_ambiguous)
        self.assertEqual(r1.min_age_months, 4)
        self.assertEqual(r1.max_age_months, 12)

        r2 = normalize_target_age("腰すわり〜2歳未満")
        self.assertFalse(r2.is_age_ambiguous)
        self.assertEqual(r2.min_age_months, 7)
        self.assertEqual(r2.max_age_months, 23)


class TestSpec3ShakyoScheduleAndIgooFilter(unittest.TestCase):
    """4. 仕様③（社協「第○何曜日」展開・igoo大人イベント除外）の検証"""

    def test_shakyo_schedule_rule_expansions(self) -> None:
        """
        指定年月の正確な date に展開されること:
        - 「毎月第3水曜日 10:00～11:30」
        - 「第2・第4土曜日 9:30〜11:00」
        - 「最終金曜日 10:00〜11:30」
        - 「偶数月第2木曜日」
        """
        # 2026年11月のカレンダー検証:
        # 2026-11-01 は日曜日
        # 水曜日: 4日(第1), 11日(第2), 18日(第3), 25日(第4)
        res_3rd_wed = expand_schedule_rule("毎月第3水曜日 10:00～11:30", 2026, 11)
        self.assertEqual(res_3rd_wed, [(date(2026, 11, 18), "10:00", "11:30")])

        # 土曜日: 7日(第1), 14日(第2), 21日(第3), 28日(第4)
        res_2_4_sat = expand_schedule_rule("第2・第4土曜日 9:30〜11:00", 2026, 11)
        self.assertEqual(
            res_2_4_sat,
            [
                (date(2026, 11, 14), "09:30", "11:00"),
                (date(2026, 11, 28), "09:30", "11:00"),
            ],
        )

        # 金曜日: 6日(第1), 13日(第2), 20日(第3), 27日(第4=最終)
        res_last_fri = expand_schedule_rule("最終金曜日 10:00〜11:30", 2026, 11)
        self.assertEqual(res_last_fri, [(date(2026, 11, 27), "10:00", "11:30")])

        # 2026年5月（金曜日が5週ある月: 1, 8, 15, 22, 29）の最終金曜日 -> 5月29日
        res_last_fri_may = expand_schedule_rule("最終金曜日 10:00〜11:30", 2026, 5)
        self.assertEqual(res_last_fri_may, [(date(2026, 5, 29), "10:00", "11:30")])

        # 偶数月第2木曜日:
        # 偶数月（2026年10月: 10/1が木曜(第1), 10/8が第2木曜） -> 2026-10-08 に展開
        res_even_oct = expand_schedule_rule("偶数月第2木曜日 10:00〜11:00", 2026, 10)
        self.assertEqual(res_even_oct, [(date(2026, 10, 8), "10:00", "11:00")])

        # 奇数月（2026年11月） -> 空リスト []
        res_even_nov = expand_schedule_rule("偶数月第2木曜日 10:00〜11:00", 2026, 11)
        self.assertEqual(res_even_nov, [])

    def test_igoo_adult_event_exclusion_and_child_friendly_inclusion(self) -> None:
        """
        igooの飲酒イベント・街コン・経営セミナーが False（除外）になり、
        親子マルシェやキッズワークショップが True になること
        """
        # 大人向け除外ケース (False)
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

        # 親子・子ども向け通過ケース (True)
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

        # IgooScraper.get_seed_records(apply_filter=True) で大人向けダミーが確実に除外されていること
        scraper = IgooScraper()
        filtered_seeds = scraper.get_seed_records(year=2026, month=11, apply_filter=True)
        unfiltered_seeds = scraper.get_seed_records(year=2026, month=11, apply_filter=False)
        self.assertLess(len(filtered_seeds), len(unfiltered_seeds))
        titles = [r.raw_title for r in filtered_seeds]
        self.assertTrue(all("飲み放題" not in t and "セミナー" not in t for t in titles))


class TestSpec4HybridDeduplication(unittest.TestCase):
    """5. 仕様④（2段階ハイブリッド名寄せの正例・負例テスト）の検証"""

    def test_positive_merge_across_three_sources_with_variations_and_cancellation(self) -> None:
        """
        【正例】前橋市HPとInstagram（@maebashi_jidoubunka）とigooに表記ゆれ
        （「前橋市児童文化センター」vs「児童文化センター こども科学館」、「11月のおはなし会」vs「おはなし会♪」）
        で掲載された同一日・同一時間帯のイベントが1件にマージされ、
        `sub_source_urls` に統合元URLが保持され、片方の `is_cancelled=True` が反映されること。
        """
        ev_date = date(2026, 11, 15)
        url_igoo = "https://www.igoo.info/events/jidoubunka-ohanashi-1115/"
        url_hp = "https://www.city.maebashi.gunma.jp/soshiki/kyoiku/jidobunka/30678.html"
        url_ig = "https://www.instagram.com/p/C_jidoubunka_nov15/"

        # 1. igoo レコード（対象年齢が曖昧、時刻は開始のみ）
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

        # 2. 前橋市公式HP レコード（明確な対象年齢・終了時刻あり）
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

        # 3. 公式Instagram (@maebashi_jidoubunka) レコード（急遽の中止告知 is_cancelled=True）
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

        # 3件が1件に統合されていること
        self.assertEqual(len(merged), 1)
        ev = merged[0]

        # 施設マスターが jidoubunka（前橋市児童文化センター）に解決されていること
        self.assertEqual(ev.facility_id, "jidoubunka")
        self.assertEqual(ev.venue_name, "前橋市児童文化センター")

        # 前橋市公式HPが primary_source_url に昇格し、他2つのURLが sub_source_urls に保持されていること
        self.assertEqual(ev.primary_source_url, url_hp)
        self.assertCountEqual(ev.sub_source_urls, [url_igoo, url_ig])

        # Instagram側の is_cancelled=True が反映されていること
        self.assertTrue(ev.is_cancelled)

        # 明確な年齢レンジ（0歳〜未就学児 = 0〜71ヶ月）と終了時刻（11:15）が補完されていること
        self.assertFalse(ev.is_age_ambiguous)
        self.assertEqual(ev.min_age_months, 0)
        self.assertEqual(ev.max_age_months, 71)
        self.assertEqual(ev.start_time, time(10, 30))
        self.assertEqual(ev.end_time, time(11, 15))
        self.assertEqual(ev.requires_reservation, False)

    def test_negative_morning_and_afternoon_sessions_never_merged(self) -> None:
        """
        【負例（極めて重要）】同じ会場・同じ開催日であっても、
        「午前の部（10:00〜11:00）」と「午後の部（14:00〜15:00）」のイベントは
        別イベントとして扱われ、絶対に1つに統合されないこと。
        """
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
        self.assertEqual(
            len(merged),
            2,
            "Morning (10:00) and Afternoon (14:00) sessions at the same venue/date must NEVER be merged!",
        )
        self.assertEqual(merged[0].start_time, time(10, 0))
        self.assertEqual(merged[1].start_time, time(14, 0))
        self.assertNotEqual(merged[0].dedup_key, merged[1].dedup_key)

    def test_negative_am_pm_in_title_without_explicit_time_never_merged(self) -> None:
        """
        開始時刻が未指定（None）であっても、タイトルに「午前」と「午後」（または「1部」と「2部」）の対立がある場合は
        別枠イベントとして非統合になること。
        """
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
