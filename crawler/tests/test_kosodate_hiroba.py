"""
前橋市子育てひろば（RSS ページネーション・おたより PDF 解析）のユニットテスト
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

from src.collectors.kosodate_hiroba import (
    _build_kosodate_hiroba_summary,
    _infer_newsletter_year_month,
    collect_kosodate_hiroba_rss,
    parse_kosodate_hiroba_newsletter_text,
)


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

        with patch("src.collectors.kosodate_hiroba._http_get_text", side_effect=fake_get_text), \
             patch("src.collectors.kosodate_hiroba._http_get_bytes", return_value=b"%PDF-mock"), \
             patch("src.collectors.kosodate_hiroba.extract_pdf_text", return_value=SAMPLE_HIROBA_NEWSLETTER_TEXT):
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



if __name__ == "__main__":
    unittest.main(verbosity=2)
