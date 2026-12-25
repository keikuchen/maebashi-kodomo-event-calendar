"""
ライブコレクター（特に igoo 個別イベント詳細ページ抽出・時刻解析・PII除去）のユニットテスト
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

from src.facilities import resolve_facility
from src.live_collectors import (
    _build_city_summary,
    _build_igoo_summary,
    _build_kosodate_hiroba_summary,
    _build_related_links,
    _extract_city_event_dates,
    _infer_newsletter_year_month,
    _truncate_text,
    ShakyoSalonRow,
    collect_city_calendar_json,
    collect_city_kosodate_updates_json,
    collect_kosodate_hiroba_rss,
    collect_shakyo_kosodate_salon_pdf,
    compute_month_window,
    extract_instagram_urls_from_html,
    find_shakyo_salon_pdf_url,
    parse_city_event_detail_html,
    parse_igoo_event_detail_html,
    parse_kosodate_hiroba_newsletter_text,
    parse_shakyo_salon_pdf_rows,
)
from src.pdf_text import extract_pdf_positioned_spans, extract_pdf_text_pure_python
from src.normalizers.age_normalizer import normalize_target_age
from src.scrapers.igoo_scraper import is_child_friendly_event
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


SAMPLE_CITY_EVENT_TABLE_HTML = """
<div id="contents-in">
  <div class="event-summary clearfix">
    <div class="left-col">
      <dl>
        <dt><span>開催場所・会場</span></dt>
        <dd>会場: 第四コミュニティセンター 2階 いきいき談話室</dd>
      </dl>
      <dl>
        <dt><span>開催日・期間</span></dt>
        <dd>2月5日から26日 毎週金曜日4回講座 午前10時から正午</dd>
      </dl>
      <dl>
        <dt><span>イベントの種類分野</span></dt>
        <dd>こども・教育 / 講座・教室</dd>
      </dl>
      <dl>
        <dt><span>申込み</span></dt>
        <dd><div>下記申込フォームでお申し込みください。</div>12月07日(月曜日)から 01月08日(金曜日)</dd>
        <dd class="inquiry-btn"><ul><li><a href="https://logoform.jp/example">フォームで申込む</a></li></ul></dd>
      </dl>
    </div>
  </div>
  <table class="table event-table">
    <caption>イベントの詳細</caption>
    <tr>
      <th scope="row">内容</th>
      <td>
        <div class="wysiwyg">
          <p>初めて子育てをするママたちが集まり、子育てに必要な知識を学べる全4回のプログラムです。</p>
          <table>
            <tr><td>1</td><td>2月5日 午前10時～正午</td><td>新しい出会い</td></tr>
            <tr><td>2</td><td>2月12日 午前10時～正午</td><td>赤ちゃんのいる生活</td></tr>
          </table>
        </div>
      </td>
    </tr>
    <tr>
      <th scope="row">対象</th>
      <td><p>2か月から5か月(令和8年8月6日～12月5日生まれ)の第一子と母親</p></td>
    </tr>
    <tr>
      <th scope="row">定員</th>
      <td>抽選 <p>14組</p></td>
    </tr>
    <tr>
      <th scope="row">費用</th>
      <td><p>テキスト代：1,045円</p></td>
    </tr>
    <tr>
      <th scope="row">持ち物</th>
      <td><p>母子健康手帳・バスタオル</p></td>
    </tr>
    <tr>
      <th scope="row">問い合わせ先</th>
      <td><p>中央公民館 電話：027-210-2199 メール：test@example.com</p></td>
    </tr>
  </table>
  <section id="event-page-slider">
    <h2>関連イベント</h2>
    <dl><dd>無関係な関連イベント</dd></dl>
  </section>
</div>
"""

SAMPLE_CITY_FREE_LAYOUT_HTML = """
<div id="contents-in">
  <div class="free-layout-area">
    <div class="wysiwyg">
      <p>だんべえ市は毎月1回、第4土曜日を原則に市場を開放するお買い物デーです。</p>
    </div>
    <h2><span>日程</span></h2>
    <div class="wysiwyg"><p>令和9年1月23日（土曜）</p></div>
    <h2><span>時間</span></h2>
    <div class="wysiwyg"><p>午前8時15分開始（売り切れ次第終了）</p></div>
    <h2><span>場所</span></h2>
    <div class="wysiwyg"><p>前橋総合卸売市場、前橋市東片貝町398番地</p></div>
    <h2><span>お問合わせ先</span></h2>
    <div class="wysiwyg"><p>電話番号：027-261-3311</p></div>
  </div>
  <div class="toiawase">
    <p>電話：027-898-5841</p>
  </div>
</div>
"""


class TestMaebashiCityDetailAndFiltering(unittest.TestCase):
    def test_parse_city_event_table_with_nested_table_and_no_pii(self) -> None:
        detail = parse_city_event_detail_html(SAMPLE_CITY_EVENT_TABLE_HTML)
        self.assertEqual(detail.venue_text, "第四コミュニティセンター 2階 いきいき談話室")
        self.assertEqual(detail.start_time, "10:00")
        self.assertEqual(detail.end_time, "12:00")
        self.assertEqual(detail.category_text, "こども・教育 / 講座・教室")
        self.assertIn("初めて子育てをするママたち", detail.content_text)
        self.assertIn("新しい出会い", detail.content_text)
        self.assertEqual(detail.target_age_text, "2か月から5か月(令和8年8月6日～12月5日生まれ)の第一子と母親")
        self.assertIn("14組", detail.capacity_text)
        self.assertIn("1,045円", detail.fee_text)
        self.assertIn("母子健康手帳", detail.belongings_text)

        summary = _build_city_summary(detail, "こども・教育", detail.venue_text, True)
        self.assertNotIn("027-210-2199", summary)
        self.assertNotIn("test@example.com", summary)
        self.assertNotIn("無関係な関連イベント", summary)
        self.assertIn("費用: テキスト代：1,045円", summary)
        self.assertIn("持ち物: 母子健康手帳", summary)

    def test_parse_city_free_layout_article(self) -> None:
        detail = parse_city_event_detail_html(SAMPLE_CITY_FREE_LAYOUT_HTML)
        self.assertEqual(detail.start_time, "08:15")
        self.assertIsNone(detail.end_time)
        self.assertEqual(detail.venue_text, "前橋総合卸売市場、前橋市東片貝町398番地")
        self.assertIn("市場を開放するお買い物デー", detail.content_text)
        summary = _build_city_summary(detail, "", detail.venue_text, None)
        self.assertNotIn("027-261-3311", summary)
        self.assertNotIn("027-898-5841", summary)

    def test_city_calendar_venue_not_overwritten_by_title_organizer_and_filters_non_childcare(self) -> None:
        sample_calendar = [
            # #9: 実会場が未登録施設でもタイトル側の「中央公民館」で上書きされないこと
            {
                "page_name": "【第四コミュニティセンター×中央公民館】ベビープログラム（BP）を開催します",
                "url": "https://www.city.maebashi.gunma.jp/soshiki/kyoiku/chuokominkan/gyomu/1/47270.html",
                "event": {
                    "event_place": "会場: 第四コミュニティセンター 2階 いきいき談話室",
                    "event_type_name": "こども・教育",
                    "event_fields": [],
                    "event_proposal_flag": 1,
                },
                "date_list": [["2027-02-05", "2027-02-05"]],
            },
            {
                "page_name": "【中央公民館】クリスマスファミリーシネマ",
                "url": "https://www.city.maebashi.gunma.jp/soshiki/kyoiku/chuokominkan/gyomu/1/99999.html",
                "event": {
                    "event_place": "前橋シネマハウス",
                    "event_type_name": "こども・教育",
                    "event_fields": [],
                    "event_proposal_flag": 0,
                },
                "date_list": [["2026-12-20", "2026-12-20"]],
            },
            {
                "page_name": "【中央公民館】地域の公園あそび",
                "url": "https://www.city.maebashi.gunma.jp/soshiki/kyoiku/chuokominkan/gyomu/1/99998.html",
                "event": {
                    "event_place": "会場: 某町内ふれあい広場",
                    "event_type_name": "こども・教育",
                    "event_fields": [],
                    "event_proposal_flag": 0,
                },
                "date_list": [["2026-12-22", "2026-12-22"]],
            },
            # #2: 市民税・県民税の申告受付を除外
            {
                "page_name": "令和9年度市民税・県民税の申告受付について",
                "url": "https://www.city.maebashi.gunma.jp/soshiki/zaimu/shiminzei/gyomu/3/1/4702.html",
                "event": {},
                "date_list": [["2027-02-16", "2027-02-16"]],
            },
            # #13: 市民健康講座・男女共同参画セミナーを除外
            {
                "page_name": "令和8年度市民健康講座〈変形性膝関節症〉",
                "url": "https://www.city.maebashi.gunma.jp/soshiki/kenko/kenkozoshin/gyomu/4/3/1/20074.html",
                "event": {"event_place": "まえばし医療センター", "event_type_name": "健康・スポーツ"},
                "date_list": [["2027-01-30", "2027-01-30"]],
            },
            {
                "page_name": "男女共同参画セミナー・市長との意見交換を開催します。",
                "url": "https://www.city.maebashi.gunma.jp/soshiki/shimin/kyouseishakaisuishinka/gyomu/5/3/51636.html",
                "event": {"event_place": "K'BIXまえばし福祉会館", "event_type_name": "その他"},
                "date_list": [["2026-12-26", "2026-12-26"]],
            },
            # 正常に残すべき一般公開市場イベント（calendar.jsonでplace空 → 詳細ページから補完）
            {
                "page_name": "前橋総合卸売市場「だんべえ市」",
                "url": "https://www.city.maebashi.gunma.jp/soshiki/noseibu/nosei/oshirase/23339.html",
                "event": {},
                "date_list": [["2027-01-23", "2027-01-23"]],
            },
        ]

        html_map = {
            "https://www.city.maebashi.gunma.jp/calendar.json": json.dumps(sample_calendar, ensure_ascii=False),
            "https://www.city.maebashi.gunma.jp/soshiki/kyoiku/chuokominkan/gyomu/1/47270.html": SAMPLE_CITY_EVENT_TABLE_HTML,
            "https://www.city.maebashi.gunma.jp/soshiki/kyoiku/chuokominkan/gyomu/1/99999.html": "<html><body></body></html>",
            "https://www.city.maebashi.gunma.jp/soshiki/kyoiku/chuokominkan/gyomu/1/99998.html": "<html><body></body></html>",
            "https://www.city.maebashi.gunma.jp/soshiki/noseibu/nosei/oshirase/23339.html": SAMPLE_CITY_FREE_LAYOUT_HTML,
        }

        with patch("src.live_collectors._http_get_text", side_effect=lambda u: html_map[u]):
            records = collect_city_calendar_json(
                window_start=date(2026, 12, 1),
                window_end=date(2027, 3, 31),
                fetch_details=True,
                detail_delay_seconds=0.0,
            )

        by_title = {r.raw_title: r for r in records}
        # 非子育てイベント3件が除外され、対象4件のみ残ること
        self.assertEqual(len(records), 4)
        self.assertNotIn("令和9年度市民税・県民税の申告受付について", by_title)
        self.assertNotIn("令和8年度市民健康講座〈変形性膝関節症〉", by_title)
        self.assertNotIn("男女共同参画セミナー・市長との意見交換を開催します。", by_title)

        # #9 & #22: 実会場が中央公民館で上書きされず、施設マスタの住所も補完されること
        bp = by_title["【第四コミュニティセンター×中央公民館】ベビープログラム（BP）を開催します"]
        self.assertEqual(bp.raw_venue_name, "第四コミュニティセンター")
        self.assertEqual(bp.address, "前橋市日吉町二丁目17番地10")
        self.assertEqual(bp.raw_start_time, "10:00")
        self.assertEqual(bp.raw_end_time, "12:00")
        self.assertIn("2か月から5か月", bp.raw_target_age)

        cinema = by_title["【中央公民館】クリスマスファミリーシネマ"]
        self.assertEqual(cinema.raw_venue_name, "前橋シネマハウス")
        self.assertEqual(cinema.address, "前橋市千代田町五丁目1番16号")

        # 施設マスタ未登録の会場でもタイトル側の中央公民館で上書きされないこと
        local_park = by_title["【中央公民館】地域の公園あそび"]
        self.assertEqual(local_park.raw_venue_name, "某町内ふれあい広場")
        self.assertIsNone(local_park.address)

        danbe = by_title["前橋総合卸売市場「だんべえ市」"]
        self.assertEqual(danbe.raw_venue_name, "前橋総合卸売市場、前橋市東片貝町398番地")
        self.assertEqual(danbe.raw_start_time, "08:15")

    def test_igoo_filter_requires_content_relevance_not_just_venue_name(self) -> None:
        # 会場名（「前橋中央イベント広場」）だけでは子育て・文化系イベントとみなさないこと
        self.assertFalse(
            is_child_friendly_event(
                title="出張カキ小屋 牡蠣奉行 炭火で食べる海鮮ＢＢＱ！ 前橋に参上！！",
                description="会場: 前橋中央イベント広場北側 炭火焼きガキの販売 有料",
                categories=["買う", "食べる"],
            )
        )
        # 飲酒・忘年会系の大人向けイベントはマルシェ名を含んでいても除外すること
        self.assertFalse(
            is_child_friendly_event(
                title="風街夕やけマルシェ・「忘年会」in 中央通り",
                description="今年の締めくくりは商店街で乾杯！おいしい料理とお酒を囲む大忘年会",
                categories=["食べる"],
            )
        )
        # 同じ会場でも子ども・体験系の内容であれば正常に通過すること
        self.assertTrue(
            is_child_friendly_event(
                title="まえばしこどもフェス2026",
                description="会場: 前橋中央イベント広場 こども縁日やキッズワークショップが大集合！",
                categories=["遊ぶ"],
            )
        )

    def test_age_normalizer_handles_birthdate_parentheses_and_elementary_grades(self) -> None:
        bp_age = normalize_target_age("2か月から5か月(令和8年8月6日～12月5日生まれ)の第一子と母親")
        self.assertFalse(bp_age.is_age_ambiguous)
        self.assertEqual(bp_age.min_age_months, 2)
        self.assertEqual(bp_age.max_age_months, 5)

        elem_age = normalize_target_age("市内に在住の小学校3年生～6年生")
        self.assertFalse(elem_age.is_age_ambiguous)
        self.assertEqual(elem_age.min_age_months, 96)
        self.assertEqual(elem_age.max_age_months, 143)


SAMPLE_HIROBA_NEWSLETTER_TEXT = """
前橋市本町2-12-1前橋プラザ元気２１2F
親子元気ルームTEL027-210-2268
ハローワークまえばしのマザーズコーナーが
子育てしながら就職を目指す方の職業相談を行います。
■日時：1/15(金)10：00～12：00
※毎月第3金曜日に行います
ぐんま保育士・保育所支援センターから
保育専任コーディネーターがきて
保育の仕事を目指す方の就職相談にお応えします。
■日時：1/18(月)10：00～14：00
※毎月第3月曜日に行います
乳幼児期の睡眠の基礎を教えていただいたあと、
質問にお答いただきます。
■講師：白石友紀さん(乳幼児睡眠コンサルタント)
■日時：1/21(木)
11：00～12：00／13：00～14：00
定員：各回5組(予約制)
参加ご希望の方は、親子元気ルーム☎027-210-2268まで
お申し込みをお願いいたします。
親子元気ルームは0～2歳の親子であそべる子育て支援のお部屋です♡
子育て相談員による子育て相談を行っています。
子育てに関すること、どんなことでも気軽にお話しください！
■相談員：楯保幸先生
〔認定こども園相愛館園長・子育てひろば理事長〕
■日時：月曜日13：00～16：00
（上記カレンダーをご参照ください）
子育て相談をご希望の際は、
前週の月曜日16時までに電話予約をお願いいたします。
《TEL027-210-2268》
2027年1月号
"""

SAMPLE_HIROBA_RSS_PAGE1 = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">
  <channel>
    <item>
      <title>子育て相談</title>
      <link>https://kosodate-hiroba.jp/events/soudan-87/</link>
      <content:encoded><![CDATA[Date: 2027年1月25日 Time: All Day]]></content:encoded>
    </item>
    <item>
      <title>親子睡眠講座</title>
      <link>https://kosodate-hiroba.jp/events/sleep-42/</link>
      <content:encoded><![CDATA[Date: 2027年1月21日 Time: All Day]]></content:encoded>
    </item>
    <item>
      <title>休館日</title>
      <link>https://kosodate-hiroba.jp/events/closed-380/</link>
      <content:encoded><![CDATA[Date: 2027年1月27日 Time: All Day]]></content:encoded>
    </item>
  </channel>
</rss>
"""

SAMPLE_HIROBA_RSS_PAGE2 = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">
  <channel>
    <item>
      <title>就活出張相談</title>
      <link>https://kosodate-hiroba.jp/events/job-16/</link>
      <content:encoded><![CDATA[Date: 2026年12月18日 Time: All Day]]></content:encoded>
    </item>
  </channel>
</rss>
"""

SAMPLE_HIROBA_NEWS_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">
  <channel>
    <item>
      <title>親子元気ルームだより【1月号】発行しました！</title>
      <link>https://kosodate-hiroba.jp/news/18338/</link>
      <pubDate>Mon, 21 Dec 2026 08:34:30 +0000</pubDate>
      <content:encoded><![CDATA[<a href="https://kosodate-hiroba.jp/wp-content/uploads/2026/12/jan2027.pdf">1月のおたよりはこちら</a>]]></content:encoded>
    </item>
  </channel>
</rss>
"""


class TestKosodateHirobaNewsletterAndPagination(unittest.TestCase):
    def test_infer_newsletter_year_month_handles_year_rollover(self) -> None:
        self.assertEqual(
            _infer_newsletter_year_month(
                "親子元気ルームだより【1月号】発行しました！",
                "Mon, 21 Dec 2026 08:34:30 +0000",
            ),
            (2027, 1),
        )
        self.assertEqual(
            _infer_newsletter_year_month(
                "親子元気ルームだより【12月号】発行しました！",
                "Thu, 26 Nov 2026 08:39:23 +0000",
            ),
            (2026, 12),
        )

    def test_parse_hiroba_newsletter_text_extracts_all_four_events_without_pii(self) -> None:
        target_age, details = parse_kosodate_hiroba_newsletter_text(
            SAMPLE_HIROBA_NEWSLETTER_TEXT,
            source_news_url="https://kosodate-hiroba.jp/news/18338/",
        )
        self.assertEqual(target_age, "0歳〜2歳と保護者（親子元気ルーム）")
        by_key = {d.title_key: d for d in details}
        self.assertEqual(
            set(by_key.keys()),
            {"子育て相談", "親子睡眠講座", "就活出張相談", "保育の仕事相談コーナー"},
        )

        # 子育て相談
        soudan = by_key["子育て相談"]
        self.assertEqual((soudan.start_time, soudan.end_time), ("13:00", "16:00"))
        self.assertTrue(soudan.requires_reservation)
        soudan_summary = _build_kosodate_hiroba_summary(soudan)
        self.assertIn("子育て相談員による子育て相談", soudan_summary)
        self.assertIn("前週の月曜日16時までに電話予約", soudan_summary)
        self.assertNotIn("027-210-2268", soudan_summary)

        # 親子睡眠講座（2部制・定員・予約制）
        sleep = by_key["親子睡眠講座"]
        self.assertEqual((sleep.start_time, sleep.end_time), ("11:00", "12:00"))
        self.assertEqual(sleep.time_text, "11:00〜12:00 / 13:00〜14:00")
        self.assertEqual(sleep.month_day, (1, 21))
        self.assertTrue(sleep.requires_reservation)
        sleep_summary = _build_kosodate_hiroba_summary(sleep)
        self.assertIn("11:00〜12:00 / 13:00〜14:00", sleep_summary)
        self.assertIn("各回5組", sleep_summary)
        self.assertNotIn("027-210-2268", sleep_summary)

        # 就活出張相談・保育の仕事相談コーナー
        self.assertEqual((by_key["就活出張相談"].start_time, by_key["就活出張相談"].end_time), ("10:00", "12:00"))
        self.assertEqual(
            (by_key["保育の仕事相談コーナー"].start_time, by_key["保育の仕事相談コーナー"].end_time),
            ("10:00", "14:00"),
        )

    def test_collect_kosodate_hiroba_rss_paginates_and_enriches_from_pdf(self) -> None:
        text_map = {
            "https://kosodate-hiroba.jp/events/feed/": SAMPLE_HIROBA_RSS_PAGE1,
            "https://kosodate-hiroba.jp/events/feed/?paged=2": SAMPLE_HIROBA_RSS_PAGE2,
            "https://kosodate-hiroba.jp/feed/": SAMPLE_HIROBA_NEWS_RSS,
        }

        def fake_get_text(url: str) -> str:
            if url in text_map:
                return text_map[url]
            raise Exception("end of pages")

        with patch("src.live_collectors._http_get_text", side_effect=fake_get_text), \
             patch("src.live_collectors._http_get_bytes", return_value=b"%PDF-mock"), \
             patch("src.live_collectors.extract_pdf_text", return_value=SAMPLE_HIROBA_NEWSLETTER_TEXT):
            records = collect_kosodate_hiroba_rss(
                window_start=date(2026, 12, 1),
                window_end=date(2027, 3, 31),
                fetch_newsletter_pdfs=True,
                max_feed_pages=3,
                detail_delay_seconds=0.0,
            )

        # 休館日は除外され、paged=1（1月2件）＋ paged=2（12月1件）の計3件が取得されること
        self.assertEqual(len(records), 3)
        by_title = {r.raw_title: r for r in records}
        self.assertIn("就活出張相談", by_title)

        sleep_rec = by_title["親子睡眠講座"]
        self.assertEqual((sleep_rec.raw_start_time, sleep_rec.raw_end_time), ("11:00", "12:00"))
        self.assertTrue(sleep_rec.requires_reservation)
        self.assertEqual(sleep_rec.source_url, "https://kosodate-hiroba.jp/news/18338/")
        self.assertIn("前橋プラザ元気21 2階", sleep_rec.address or "")
        self.assertIn("11:00〜12:00 / 13:00〜14:00", sleep_rec.raw_description)
        self.assertNotIn("027-210-2268", sleep_rec.raw_description)

        soudan_rec = by_title["子育て相談"]
        self.assertEqual((soudan_rec.raw_start_time, soudan_rec.raw_end_time), ("13:00", "16:00"))
        self.assertTrue(soudan_rec.requires_reservation)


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


SAMPLE_CITY_WORKSHOP_HTML = """
<div class="free-layout-area">
  <p>前橋市では、こどもの権利について分かりやすく学べる動画の制作を進めています。</p>
  <p>動画へのセリフ吹き込みやイラスト制作体験も実施します！</p>
  <p><a href="/sample.pdf">チラシはこちら(PDFファイル:2.2MB)</a></p>
  <h2>日時</h2>
  <p>令和9年1月16日(土曜日)<br />時間は対象によって異なります。<br />(1) 10時00分から12時30分<br />(2) 14時30分から17時00分</p>
  <h2>場所</h2>
  <p>前橋市保健センター 4階会議室<br />(朝日町三丁目36-17)</p>
  <h2>対象</h2>
  <p>(1) 市内在住または在学の小学4年生から小学6年生<br />(2) 市内在住または在学の中学1年生から中学3年生</p>
  <h2>定員</h2>
  <p>(1)、(2)ともに先着20名</p>
  <h2>申込み</h2>
  <p>下記リンクからお申し込みください。<br />申込期限：令和9年1月12日(火曜日)</p>
</div>
<div class="toiawase">
  <p>電話：027-212-0883</p>
</div>
"""


class TestCityKosodateUpdatesAndSummaryLimits(unittest.TestCase):
    def test_extract_city_event_dates_reiwa_western_and_year_rollover(self) -> None:
        self.assertEqual(
            _extract_city_event_dates("令和9年1月16日(土曜日)\n(1) 10時00分から12時30分"),
            [date(2027, 1, 16)],
        )
        self.assertEqual(
            _extract_city_event_dates("2027年2月5日(金曜日)"),
            [date(2027, 2, 5)],
        )
        # 11月公開の記事で「1月22日」と年省略されている場合は翌年1月へ補完されること
        self.assertEqual(
            _extract_city_event_dates("1月22日（金曜日）", anchor_date=date(2026, 11, 24)),
            [date(2027, 1, 22)],
        )

    def test_collect_city_kosodate_updates_recovers_workshop_and_skips_duplicates_and_reports(self) -> None:
        updates_json = json.dumps(
            [
                {
                    "page_name": "「こどもまんなかワークショップ〜みんなでこどもの権利動画の内容を考えよう！〜」を開催します！",
                    "url": "https://www.city.maebashi.gunma.jp/kosodate_kyoiku/3/1/52034.html",
                    "publish_datetime": "2026-12-17T16:57:54+09:00",
                    "tag": [{"tag_name": "お知らせ"}, {"tag_name": "イベント情報"}, {"tag_name": "こども"}],
                },
                {
                    "page_name": "【第四コミュニティセンター×中央公民館】ベビープログラム（BP）を開催します",
                    "url": "https://www.city.maebashi.gunma.jp/kosodate_kyoiku/2/4/51491.html",
                    "publish_datetime": "2026-11-26T10:00:00+09:00",
                    "tag": [{"tag_name": "イベント情報"}],
                },
                {
                    "page_name": "令和8年度 第5回前橋市はたちのつどいの開催について",
                    "url": "https://www.city.maebashi.gunma.jp/kosodate_kyoiku/3/6/5/11075.html",
                    "publish_datetime": "2026-11-16T10:00:00+09:00",
                    "tag": [{"tag_name": "イベント情報"}],
                },
                {
                    "page_name": "第55回前橋市青少年健全育成大会を開催しました!",
                    "url": "https://www.city.maebashi.gunma.jp/kosodate_kyoiku/3/6/5/21721.html",
                    "publish_datetime": "2026-12-01T10:00:00+09:00",
                    "tag": [{"tag_name": "イベント情報"}],
                },
                {
                    "page_name": "児童手当についてご案内します",
                    "url": "https://www.city.maebashi.gunma.jp/kosodate_kyoiku/4/4/47317.html",
                    "publish_datetime": "2026-12-10T10:00:00+09:00",
                    "tag": [{"tag_name": "お知らせ"}],
                },
            ],
            ensure_ascii=False,
        )

        def fake_get_text(url: str) -> str:
            if url.endswith("index.update.json"):
                return updates_json
            if url.endswith("52034.html"):
                return SAMPLE_CITY_WORKSHOP_HTML
            raise AssertionError(f"Unexpected detail fetch: {url}")

        with patch("src.live_collectors._http_get_text", side_effect=fake_get_text):
            records = collect_city_kosodate_updates_json(
                window_start=date(2026, 12, 1),
                window_end=date(2027, 3, 31),
                exclude_titles={"【第四コミュニティセンター×中央公民館】ベビープログラム（BP）を開催します"},
                detail_delay_seconds=0.0,
            )

        self.assertEqual(len(records), 1)
        rec = records[0]
        self.assertEqual(rec.event_date, date(2027, 1, 16))
        self.assertEqual((rec.raw_start_time, rec.raw_end_time), ("10:00", "12:30"))
        self.assertEqual(rec.raw_venue_name, "前橋市保健センター")
        self.assertEqual(rec.address, "前橋市朝日町三丁目36番17号")
        self.assertTrue(rec.requires_reservation)
        self.assertIn("時間: (1) 10時00分から12時30分 / (2) 14時30分から17時00分", rec.raw_description)
        self.assertIn("定員: (1)、(2)ともに先着20名", rec.raw_description)
        self.assertNotIn("PDFファイル", rec.raw_description)
        self.assertNotIn("027-212-0883", rec.raw_description)

        # 小学4年〜6年＋中学1年〜3年の複数学年レンジが 108〜179ヶ月 へ正規化されること
        age = normalize_target_age(rec.raw_target_age)
        self.assertFalse(age.is_age_ambiguous)
        self.assertEqual((age.min_age_months, age.max_age_months), (108, 179))

    def test_baby_program_belongings_not_truncated_mid_word(self) -> None:
        belongings = (
            "お出かけに必要な物を示していますので、参考にしてBPにご参加ください。"
            " ・着替え一組 ・オムツ2～3枚 ・おしりふき ・ビニール袋"
            " ・ガーゼハンカチやハンドタオル・バスタオルなど大きめのタオル1枚"
            "・タオルの下に敷くレジャーシート・お茶・お気に入りのおもちゃ"
            "・母子健康手帳・健康手帳・粉ミルク・お湯・哺乳瓶（必要な人）"
        )
        html = f"""
        <table class="table event-table">
          <tr><th>内容</th><td>初めて子育てをするママたちが集まる全4回のプログラムです。</td></tr>
          <tr><th>持ち物</th><td>{belongings}</td></tr>
        </table>
        """
        detail = parse_city_event_detail_html(html)
        summary = _build_city_summary(detail, "こども・教育", "第四コミュニティセンター", True)
        self.assertIn("哺乳瓶（必要な人）", summary)
        self.assertNotIn("タ…", summary)

        # 万一上限を超える長い文章・箇条書きは区切り位置を探さず max_chars で打ち切り、末尾に '…' が付くこと
        long_bullets = "・着替え一組 ・オムツ2〜3枚 ・おしりふき ・ビニール袋 ・バスタオル大きめ ・レジャーシート"
        truncated = _truncate_text(long_bullets, max_chars=42)
        self.assertEqual(truncated, long_bullets[:42].rstrip() + "…")

        long_sentences = "親子で楽しく参加できる体験イベントです。動きやすい服装でお越しください。当日は受付で名簿に記入してください。"
        truncated_sentence = _truncate_text(long_sentences, max_chars=42)
        self.assertEqual(truncated_sentence, long_sentences[:42].rstrip() + "…")


class TestShakyoSalonPdfCollector(unittest.TestCase):
    def test_find_shakyo_salon_pdf_url_extracts_relative_link(self) -> None:
        html = """
        <div class="main">
          <a href="../other/guide.pdf">利用案内</a>
          <a href="item/a9af49209d0a0e1d733f664af8e350c4.pdf">令和7年度 子育てサロン一覧表</a>
        </div>
        """
        url = find_shakyo_salon_pdf_url(
            html,
            base_url="https://www.mae-shakyo.or.jp/kodomo/folder108/kosodate_salon.html",
        )
        self.assertEqual(
            url,
            "https://www.mae-shakyo.or.jp/kodomo/folder108/item/a9af49209d0a0e1d733f664af8e350c4.pdf",
        )

    def test_pdf_objstm_and_split_contents_extract_positioned_spans(self) -> None:
        import zlib

        # /ObjStm 内に Page オブジェクトと Font オブジェクトが格納され、
        # /Contents が複数ストリームに分割された PDF 1.6 相当バイト列を構築して検証
        cmap_stream = zlib.compress(
            b"beginbfchar\n<0001> <5730>\n<0002> <533A>\n<0003> <5CA9>\n<0004> <795E>\nendbfchar\n"
        )
        content_part1 = zlib.compress(b"BT\n/TT0 1 Tf\n10 0 0 10 38 540 Tm\n(No)Tj\n/C2_0 1 Tf\n1.5 0 Td\n<00010002>Tj\n")
        content_part2 = zlib.compress(b"/TT0 1 Tf\n-1.5 -2 Td\n(1)Tj\n/C2_0 1 Tf\n1.5 0 Td\n<00030004>Tj\nET\n")

        page_obj = b"<</Type/Page/Contents[3 0 R 4 0 R]/Resources<</Font<</C2_0 5 0 R/TT0 6 0 R>>>>>>"
        font_obj = b"<</Type/Font/Subtype/Type0/ToUnicode 2 0 R>>"
        font_tt0 = b"<</Type/Font/Subtype/TrueType>>"
        # ObjStm header: "10 0 5 <off5> 6 <off6> "
        off5 = len(page_obj) + 1
        off6 = off5 + len(font_obj) + 1
        objstm_hdr = f"10 0 5 {off5} 6 {off6} ".encode("latin1")
        objstm_body = objstm_hdr + page_obj + b"\n" + font_obj + b"\n" + font_tt0
        objstm_compressed = zlib.compress(objstm_body)

        pdf_bytes = (
            b"%PDF-1.6\n"
            + f"1 0 obj\n<</Type/ObjStm/N 3/First {len(objstm_hdr)}/Filter/FlateDecode>>\nstream\n".encode("latin1")
            + objstm_compressed
            + b"\nendstream\nendobj\n"
            + b"2 0 obj\n<</Filter/FlateDecode>>\nstream\n"
            + cmap_stream
            + b"\nendstream\nendobj\n"
            + b"3 0 obj\n<</Filter/FlateDecode>>\nstream\n"
            + content_part1
            + b"\nendstream\nendobj\n"
            + b"4 0 obj\n<</Filter/FlateDecode>>\nstream\n"
            + content_part2
            + b"\nendstream\nendobj\n%%EOF\n"
        )

        pages = extract_pdf_positioned_spans(pdf_bytes)
        self.assertEqual(len(pages), 1)
        texts = [t for _, _, t in pages[0]]
        self.assertEqual(texts, ["No", "地区", "1", "岩神"])
        self.assertIn("岩神", extract_pdf_text_pure_python(pdf_bytes))

    def test_collect_shakyo_kosodate_salon_pdf_expands_and_normalizes(self) -> None:
        sample_html = '<a href="/kodomo/item/salon.pdf">令和7年度 子育てサロン一覧表</a>'
        sample_rows = [
            ShakyoSalonRow(
                no="1",
                area="岩神",
                salon_name="子育てサロンひまわり",
                venue_name="第三コミュニティセンタ-",
                schedule_rule="第3水曜日",
                time_text="10:00-11:30",
                target_age="主に0~3歳程度の親と子",
                organizer="北部地区民児協",
            ),
            ShakyoSalonRow(
                no="2",
                area="中部",
                salon_name="子育てサロン ゆるいく",
                venue_name="楽歩道前橋公園・前橋市中央公民館",
                schedule_rule="火曜日",
                time_text="10:00-11:30",
                target_age="子育て中の親と子",
                organizer="子育てネットワークゆるいく",
            ),
            ShakyoSalonRow(
                no="5",
                area="上川淵",
                salon_name="広瀬どんぐりっ子",
                venue_name="前橋市ひろせ老人福祉センター",
                schedule_rule="第2火曜日",
                time_text="10:00-11:30",
                target_age="就園前の乳幼児と子育て中の親",
                organizer="子育てサロン 広瀬どんぐりっ子",
            ),
            ShakyoSalonRow(
                no="10",
                area="芳賀",
                salon_name="サマンサ",
                venue_name="K'BIXまえばし福祉会館内おもちゃの図書館",
                schedule_rule="第4木曜日",
                time_text="10:00-11:30",
                target_age="子どもおよび保護者",
                organizer="NPO カウンセリング&コミュニケーション・μ",
            ),
            ShakyoSalonRow(
                no="24",
                area="粕川",
                salon_name="Happy&Smile",
                venue_name="",
                schedule_rule="土日祝",
                time_text="",
                target_age="0歳~中学生",
                organizer="Happy&Smile",
            ),
            ShakyoSalonRow(
                no="25",
                area="富士見",
                salon_name="子育てひろば",
                venue_name="ふじみ老人福祉センター体操室",
                schedule_rule="第4月曜日",
                time_text="10:00-12:00",
                target_age="市内未就学児とその保護者",
                organizer="富士見地区民児協",
            ),
        ]

        with patch("src.live_collectors._http_get_text", return_value=sample_html), \
             patch("src.live_collectors._http_get_bytes", return_value=b"%PDF-mock"), \
             patch("src.live_collectors.parse_shakyo_salon_pdf_rows", return_value=sample_rows):
            records = collect_shakyo_kosodate_salon_pdf(
                window_start=date(2026, 12, 1),
                window_end=date(2027, 1, 31),
            )

        titles = {r.raw_title for r in records}
        # 会場空欄・不定期「土日祝」の Happy&Smile はスキップされること
        self.assertNotIn("Happy&Smile", titles)
        self.assertIn("子育てサロンひまわり", titles)
        self.assertIn("子育てサロン ゆるいく", titles)
        self.assertIn("【上川淵地区】子育てサロン「広瀬どんぐりっ子」", titles)
        self.assertIn("【芳賀地区】子育てサロン「サマンサ」", titles)
        self.assertIn("【富士見地区】子育てひろば", titles)

        # 第三コミュニティセンタ- のハイフン表記揺れが公式施設・住所へ解決されること
        himawari = [r for r in records if r.raw_title == "子育てサロンひまわり"]
        self.assertEqual([r.event_date for r in himawari], [date(2026, 12, 16), date(2027, 1, 20)])
        self.assertEqual(himawari[0].raw_venue_name, "第三コミュニティセンター")
        self.assertEqual(himawari[0].address, "前橋市岩神町三丁目1番1号")

        # 毎週火曜日（ゆるいく）は年末年始（2026-12-29）が自動除外されること
        yuruiku_dates = [r.event_date for r in records if r.raw_title == "子育てサロン ゆるいく"]
        self.assertNotIn(date(2026, 12, 29), yuruiku_dates)
        self.assertIn(date(2026, 12, 22), yuruiku_dates)
        self.assertIn(date(2027, 1, 5), yuruiku_dates)

        # K'BIXまえばし福祉会館が総合福祉会館の住所へ解決され、サマンサの公式サイトURLが関連リンクへ付与されること
        samantha = [r for r in records if "サマンサ" in r.raw_title][0]
        self.assertEqual(samantha.address, "前橋市日吉町二丁目17番地10")
        self.assertEqual(samantha.sub_source_urls, ["https://www.npo-ccm.org/"])

        # ゆるいくの公式Facebookが関連リンクに付与され、注記が主催者SNS・公式サイト等案内になっていること
        yuruiku_first = [r for r in records if r.raw_title == "子育てサロン ゆるいく"][0]
        self.assertEqual(yuruiku_first.sub_source_urls, ["https://www.facebook.com/yuruikugunma/"])
        self.assertIn("主催者のSNS・公式サイトや地域の公民館報等でご確認ください", yuruiku_first.raw_description)
        self.assertNotIn("お出かけ前に前橋市社会福祉協議会ページをご確認ください", yuruiku_first.raw_description)

        # 下川淵地区子育てサロンに公式Instagramが関連リンクとして付与されること
        with patch("src.live_collectors._http_get_text", return_value=sample_html), \
             patch("src.live_collectors._http_get_bytes", return_value=b"%PDF-mock"), \
             patch(
                 "src.live_collectors.parse_shakyo_salon_pdf_rows",
                 return_value=[
                     ShakyoSalonRow(
                         no="7",
                         area="下川淵",
                         salon_name="下川淵地区子育てサロン",
                         venue_name="下川淵公民館",
                         schedule_rule="第2,4木曜日",
                         time_text="10:00-11:30",
                         target_age="未就学児および子育て中の親",
                         organizer="下川淵地区民児協",
                     )
                 ],
             ):
            shimo_records = collect_shakyo_kosodate_salon_pdf(
                window_start=date(2026, 12, 1),
                window_end=date(2026, 12, 31),
            )
        self.assertTrue(shimo_records)
        self.assertEqual(
            shimo_records[0].sub_source_urls,
            ["https://www.instagram.com/simokawafuchi_kosodatesalon/"],
        )

        # 就園前が 0〜35ヶ月、また「主に0~3歳程度」「0~3歳の幼児とその保護者」が 0〜47ヶ月に正規化されること
        age_res = normalize_target_age("就園前の乳幼児と子育て中の親")
        self.assertFalse(age_res.is_age_ambiguous)
        self.assertEqual((age_res.min_age_months, age_res.max_age_months), (0, 35))

        age_0_3 = normalize_target_age("主に0~3歳程度の親と子")
        self.assertEqual((age_0_3.min_age_months, age_0_3.max_age_months), (0, 47))

        age_0_3_toddler = normalize_target_age("0~3歳の幼児とその保護者")
        self.assertEqual((age_0_3_toddler.min_age_months, age_0_3_toddler.max_age_months), (0, 47))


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
        from src.live_collectors import LiveCollectionResult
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
        from src.live_collectors import _http_get_raw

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
             patch("src.live_collectors.time.sleep") as mock_sleep:
            body = _http_get_raw("https://example.com", accept="*/*", max_attempts=3, backoff_seconds=0.1)
        self.assertEqual(body, b"ok")
        self.assertEqual(mock_open.call_count, 2)
        self.assertEqual(mock_sleep.call_count, 1)

        err_403 = urllib.error.HTTPError("https://example.com", 403, "Forbidden", {}, None)
        with patch("urllib.request.urlopen", side_effect=err_403) as mock_open_403, \
             patch("src.live_collectors.time.sleep") as mock_sleep_403:
            with self.assertRaises(urllib.error.HTTPError):
                _http_get_raw("https://example.com", accept="*/*", max_attempts=3, backoff_seconds=0.1)
        self.assertEqual(mock_open_403.call_count, 1)
        self.assertEqual(mock_sleep_403.call_count, 0)


class TestShakyoKodomoShokudoCollector(unittest.TestCase):
    """社協「こどもの居場所一覧（こども食堂）」HTML からの定期開催展開・PII除外・リンク抽出検証"""

    def test_collect_shakyo_kodomo_shokudo_expands_fixed_skips_ambiguous_and_scrubs_pii(self) -> None:
        from src.live_collectors import collect_shakyo_kodomo_shokudo, parse_shakyo_kodomo_shokudo_html
        from src.export_events import infer_collector_names_for_serialized_event

        sample_html = """
        <div id="main">
          <h2 id="01">子ども食堂SOAR</h2>
          <h3>開催日</h3>
          <p>毎週月、水、金曜日<br>変更がある場合はInstagramでお知らせします。</p>
          <h3>場所</h3>
          <p>前橋市堀越町933</p>
          <h3>活動内容</h3>
          <p>・子ども食堂（18歳まで無料）<br>・子どもや地域の方の居場所作り</p>
          <h3>申込・連絡先</h3>
          <p>代表 山田太郎 電話：090-1234-5678 メール：secret@example.com<br>
             <a href="https://www.instagram.com/kodomosyokudou.soar?stkn=abc&amp;utm_source=qr">Instagram</a></p>

          <h2 id="05">こまがたつくし</h2>
          <h3>開催日</h3>
          <p>毎月第１金曜日 16:00~18:30</p>
          <h3>場所</h3>
          <p>前橋市駒形町695-3</p>
          <h3>活動内容</h3>
          <p>・お弁当配布と学生ボランティアとの外遊びを中心に実施しています。<br>
             ・<a href="https://komagatatsukushi.wixsite.com/kids?fbclid=xyz">こまがたつくし（ホームページ）</a></p>
          <h3>申込・連絡先</h3>
          <p>代表 佐藤花子 電話：027-200-0000</p>

          <h2 id="06">こども食堂のあ</h2>
          <h3>開催日</h3>
          <p>毎月最終土曜日 17:00~18:30（事前予約要）</p>
          <h3>場所</h3>
          <p>前橋市日吉町2-10-10 前橋キリスト教会</p>
          <h3>活動内容</h3>
          <p>・月一回の食糧支援<br>
             <a href="https://maebashi-fdk.org/top/syokudonoa/">HP</a>
             <a href="https://www.instagram.com/kodomoshokudonoa/?utm_source=qr">Instagram</a></p>

          <h2 id="11">ユニバーサルカフェはーと</h2>
          <h3>開催日</h3>
          <p>毎月１回（第１または第２日曜日）10:00~13:30（要事前予約）</p>
          <h3>場所</h3>
          <p>前橋市鼻毛石町1991-49</p>
          <h3>活動内容</h3>
          <p>・月1回のこども食堂</p>

          <h2 id="20">おおごカフェ</h2>
          <h3>開催日</h3>
          <p>☆次回開催日：<br>☆第1回は2024年6月17日に開催されました！</p>
          <h3>場所</h3>
          <p>大胡公民館（前橋市河原浜町480）</p>
          <h3>活動内容</h3>
          <p>・どなたでも参加可能です</p>

          <h2 id="27">ふらっとこども食堂</h2>
          <h3>開催日</h3>
          <p>毎月第3日曜日 12：00～14：00<br>※予約なしでも参加可能です。</p>
          <h3>場所</h3>
          <p>コミュニティーセンターふらっと<br>〒371-0232 群馬県前橋市茂木町95-1</p>
          <h3>活動内容</h3>
          <p>地域の方がふらっと遊びに来ることができるこども食堂です。<br>↓詳しくはチラシをご覧ください！↓</p>
          <h3>お問合せ先</h3>
          <p>担当：鈴木 090-9999-8888 <a href="/kodomo/">サイト内ナビ</a></p>
        </div>
        """

        entries = parse_shakyo_kodomo_shokudo_html(sample_html)
        self.assertEqual(len(entries), 6)

        with patch("src.live_collectors._http_get_text", return_value=sample_html):
            records = collect_shakyo_kodomo_shokudo(date(2027, 1, 1), date(2027, 2, 28))

        titles = {r.raw_title for r in records}
        # 定期ルールが明確な4団体のみ展開され、曖昧・不定期（#11, #20）は除外されること
        self.assertEqual(titles, {"子ども食堂SOAR", "こまがたつくし", "こども食堂のあ", "ふらっとこども食堂"})

        # #05 こまがたつくし（毎月第1金曜日）: 2027-01-01 は年末年始ガードでスキップされ、2027-02-05 のみ展開
        tsukushi = [r for r in records if r.raw_title == "こまがたつくし"]
        self.assertEqual([r.event_date for r in tsukushi], [date(2027, 2, 5)])
        self.assertEqual(tsukushi[0].sub_source_urls, ["https://komagatatsukushi.wixsite.com/kids"])

        # #06 こども食堂のあ（毎月最終土曜日）: 1/30, 2/27、予約要、会場・住所分離、トラッキング除去
        noa = [r for r in records if r.raw_title == "こども食堂のあ"]
        self.assertEqual([r.event_date for r in noa], [date(2027, 1, 30), date(2027, 2, 27)])
        self.assertEqual(noa[0].raw_venue_name, "前橋キリスト教会")
        self.assertEqual(noa[0].address, "前橋市日吉町2-10-10")
        self.assertTrue(noa[0].requires_reservation)
        self.assertEqual(
            noa[0].sub_source_urls,
            ["https://maebashi-fdk.org/top/syokudonoa/", "https://www.instagram.com/kodomoshokudonoa/"],
        )
        self.assertEqual(
            noa[0].source_url,
            "https://www.mae-shakyo.or.jp/kodomo/kodomo-shokudou/post.html#06",
        )
        self.assertEqual(
            infer_collector_names_for_serialized_event({"primarySourceUrl": noa[0].source_url}),
            ("shakyo_kodomo_shokudo",),
        )

        # #27 ふらっとこども食堂: 予約不要、郵便番号・県名除去、不要なチラシ案内行除去、サイト内ナビURL除外
        flat = [r for r in records if r.raw_title == "ふらっとこども食堂"]
        self.assertEqual([r.event_date for r in flat], [date(2027, 1, 17), date(2027, 2, 21)])
        self.assertFalse(flat[0].requires_reservation)
        self.assertEqual(flat[0].raw_venue_name, "コミュニティーセンターふらっと")
        self.assertEqual(flat[0].address, "前橋市茂木町95-1")
        self.assertEqual(flat[0].sub_source_urls, [])
        self.assertNotIn("チラシをご覧ください", flat[0].raw_description)

        # PII（個人名・電話・メール）が全レコードに一切混入しないこと
        for r in records:
            blob = f"{r.raw_title} {r.raw_venue_name} {r.address or ''} {r.raw_description}"
            for pii in ("山田太郎", "佐藤花子", "鈴木", "090-", "027-", "secret@example.com"):
                self.assertNotIn(pii, blob)


if __name__ == "__main__":
    unittest.main(verbosity=2)
