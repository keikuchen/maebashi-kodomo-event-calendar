"""
前橋市公式HP（イベントカレンダー JSON・子育て新着 JSON・詳細ページパーサー・対象年齢正規化）のユニットテスト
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

from src.collectors.common import _truncate_text
from src.collectors.maebashi_city import (
    _build_city_summary,
    _extract_city_event_dates,
    collect_city_calendar_json,
    collect_city_kosodate_updates_json,
    parse_city_event_detail_html,
)
from src.normalizers.age_normalizer import normalize_target_age
from src.scrapers.igoo_scraper import is_child_friendly_event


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

        with patch("src.collectors.maebashi_city._http_get_text", side_effect=lambda u: html_map[u]):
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

        with patch("src.collectors.maebashi_city._http_get_text", side_effect=fake_get_text):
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



if __name__ == "__main__":
    unittest.main(verbosity=2)
