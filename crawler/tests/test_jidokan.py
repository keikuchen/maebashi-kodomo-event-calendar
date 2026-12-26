"""
前橋市の児童館（全7館）月別おたより PDF コレクター (`src.collectors.jidokan`) の単体テスト。
"""
from __future__ import annotations

from datetime import date
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from src.collectors.jidokan import (
    JIDOKAN_FACILITY_SPECS,
    JIDOKAN_LIST_PAGE_URL,
    _parse_dates_from_anchor_lines,
    _parse_next_month_preview_lines,
    _parse_times_from_text,
    collect_jidokan_pdfs,
    find_jidokan_newsletter_pdfs,
    parse_jidokan_pdf_events,
)
from src.export_events import infer_collector_names_for_serialized_event
from src.normalizers import deduplicate_and_merge_events
from src.normalizers.age_normalizer import normalize_target_age


SAMPLE_JIDOKAN_LIST_HTML = """
<table>
  <tr>
    <td rowspan="5">前橋市</td>
    <td>日吉児童館（総合福祉会館内）<a href="/material/files/group/187/hiyoshiannair8.pdf">日吉児童館案内</a></td>
    <td>
      <a href="/material/files/group/187/hiyoshi812.pdf">12月のおたより(PDFファイル:416KB)</a>
      <a href="/material/files/group/187/hiyoshi91.pdf">1月のおたより(PDFファイル:221KB)</a>
    </td>
    <td><a href="/material/files/group/187/hiyoshinenkan.pdf">令和8年度日吉児童館年間行事計画</a></td>
  </tr>
  <tr>
    <td>グローバルキッズパーク児童館あさくら</td>
    <td><a href="/material/files/group/187/asakura91.pdf">1月のおたより(PDFファイル:4.5MB)</a></td>
  </tr>
  <tr>
    <td rowspan="2">NPO法人 すみれの会</td>
    <td>ふじみじどうかん</td>
    <td><a href="/material/files/group/187/fujimi91.pdf">1月のおたより(PDFファイル:461KB)</a></td>
  </tr>
  <tr>
    <td>ふじみじどうかんアリス（分館）</td>
    <td><a href="/material/files/group/187/alice91.pdf">1月のおたより(PDFファイル:523KB)</a></td>
  </tr>
</table>
"""


class TestJidokanCollector(unittest.TestCase):
    def test_find_jidokan_newsletter_pdfs_filters_to_monthly_only(self) -> None:
        links = find_jidokan_newsletter_pdfs(SAMPLE_JIDOKAN_LIST_HTML)
        self.assertEqual(len(links), 5)

        by_id = [(lk.facility.facility_id, lk.label_month, lk.pdf_url) for lk in links]
        self.assertIn(
            ("hiyoshi_jidoukan", 12, "https://www.city.maebashi.gunma.jp/material/files/group/187/hiyoshi812.pdf"),
            by_id,
        )
        self.assertIn(
            ("hiyoshi_jidoukan", 1, "https://www.city.maebashi.gunma.jp/material/files/group/187/hiyoshi91.pdf"),
            by_id,
        )
        self.assertIn(
            ("asakura_jidoukan", 1, "https://www.city.maebashi.gunma.jp/material/files/group/187/asakura91.pdf"),
            by_id,
        )
        # 「ふじみじどうかんアリス」が「ふじみじどうかん」へ誤吸収されないこと
        self.assertIn(
            ("fujimi_jidoukan", 1, "https://www.city.maebashi.gunma.jp/material/files/group/187/fujimi91.pdf"),
            by_id,
        )
        self.assertIn(
            ("fujimi_alice_jidoukan", 1, "https://www.city.maebashi.gunma.jp/material/files/group/187/alice91.pdf"),
            by_id,
        )
        # 案内 PDF や年間行事計画 PDF は含まれないこと
        for lk in links:
            self.assertNotIn("annai", lk.pdf_url)
            self.assertNotIn("nenkan", lk.pdf_url)

    def test_parse_times_handles_missing_wave_dash_and_spaced_digits(self) -> None:
        self.assertEqual(_parse_times_from_text("日時:1月13日(水)10:30~11:30"), ("10:30", "11:30", ""))
        self.assertEqual(_parse_times_from_text("日時:1月13日(水)10:30 11:30"), ("10:30", "11:30", ""))
        self.assertEqual(_parse_times_from_text("日時:1月13日(水)10:3011:30"), ("10:30", "11:30", ""))
        self.assertEqual(_parse_times_from_text("12月7日(月)16:0 0~16:45"), ("16:00", "16:45", ""))
        self.assertEqual(_parse_times_from_text("1月28日(木)10:30~"), ("10:30", None, ""))
        self.assertEqual(_parse_times_from_text("1月4日(月)~7日(木)終日"), (None, None, "終日"))
        self.assertEqual(_parse_times_from_text("1月7日(火)午前中"), (None, None, "午前中"))

    def test_parse_dates_variants(self) -> None:
        # スラッシュ複数日（(計5回月曜日) の「月」に阻害されないこと）
        self.assertEqual(
            _parse_dates_from_anchor_lines("日程:1/18 1/25 2/1 2/8 2/15 (計5回月曜日)", 2027, 1),
            [date(2027, 1, 18), date(2027, 1, 25), date(2027, 2, 1), date(2027, 2, 8), date(2027, 2, 15)],
        )
        # 連続期間（日曜休館日をスキップ）
        self.assertEqual(
            _parse_dates_from_anchor_lines("1月4日(月)~7日(木)終日", 2027, 1),
            [date(2027, 1, 4), date(2027, 1, 5), date(2027, 1, 6), date(2027, 1, 7)],
        )
        # 月省略の複数日
        self.assertEqual(
            _parse_dates_from_anchor_lines("・日時...・5日・19日(火)16:00~16:40", 2027, 1),
            [date(2027, 1, 5), date(2027, 1, 19)],
        )
        # 未定はスキップ
        self.assertEqual(
            _parse_dates_from_anchor_lines("・日時...未定(後日案内)", 2027, 1),
            [],
        )

    def test_parse_next_month_preview_preserves_common_nouns_and_consecutive_days(self) -> None:
        lines = [
            "2月の予定",
            "9日(火)手形スタンプ当日",
            "10日(水)",
            "17日(水)お店屋さんごっこ",
            "26日(金)ひなまつり制作",
            "27日(土)",
        ]
        previews = _parse_next_month_preview_lines(lines, preview_month=2, base_year=2027, base_month=1)
        got = [(e.event_date, e.title) for e in previews]
        self.assertEqual(
            got,
            [
                (date(2027, 2, 9), "手形スタンプ"),
                (date(2027, 2, 10), "手形スタンプ"),
                (date(2027, 2, 17), "お店屋さんごっこ"),
                (date(2027, 2, 26), "ひなまつり制作"),
                (date(2027, 2, 27), "ひなまつり制作"),
            ],
        )

    def test_spatial_column_parsing_resolves_shuffled_text_boxes_and_scrubs_pii(self) -> None:
        # Word テキストボックス由来でストリーム順が視覚順と入れ替わっているケースを再現
        # Col 0 (x=55): ベビーマッサージ(1/13), あそぼ~(1/22)
        # Col 1 (x=240): 節分制作(1/23)
        shuffled_spans = [
            # ヘッダ・カレンダー（y=720〜520）
            (55.0, 790.0, "2027年1月"),
            (55.0, 720.0, "日"), (120.0, 720.0, "月"), (190.0, 720.0, "火"),
            (260.0, 720.0, "水"), (330.0, 720.0, "木"), (400.0, 720.0, "金"), (470.0, 720.0, "土"),
            (55.0, 680.0, "3"), (120.0, 680.0, "4"), (190.0, 680.0, "5"),
            (55.0, 560.0, "24"), (120.0, 560.0, "25"), (470.0, 560.0, "30"),
            (55.0, 530.0, "31"),
            # ストリーム上は Col 1 の日時が先に出て、Col 0 のタイトルが後に出る（シャッフル状態）
            (240.0, 420.0, "日時：１月２３日（土）１０：１５～"),
            (240.0, 405.0, "対象：３歳～"),
            (240.0, 390.0, "講師：山田花子先生"),
            (240.0, 375.0, "申込：１月８日（金）～"),
            (55.0, 450.0, "ベビーマッサージ"),
            (260.0, 440.0, "節分制作"),
            (55.0, 430.0, "日時：１月１３日（水）１０：３０～"),
            (55.0, 415.0, "対象：２か月～ハイハイまで"),
            (55.0, 400.0, "講師：佐藤太郎さん"),
            (55.0, 385.0, "TEL 027-265-1955"),
            (55.0, 370.0, "申込：１２月２５日（金）～"),
            (60.0, 240.0, "あそぼ～（手型をとろう）"),
            (55.0, 220.0, "日時：１月２２日（金）１０：３０～"),
            (55.0, 205.0, "対象：概ね３歳未満"),
            (55.0, 190.0, "自由参加です"),
        ]
        spec = next(s for s in JIDOKAN_FACILITY_SPECS if s.facility_id == "asakura_jidoukan")

        with patch("src.collectors.jidokan.extract_pdf_positioned_spans", return_value=[shuffled_spans]):
            details, previews = parse_jidokan_pdf_events(
                pdf_bytes=b"%PDF-mock",
                facility=spec,
                label_month=1,
                reference_date=date(2026, 12, 26),
            )

        self.assertEqual(len(previews), 0)
        by_date = {e.event_date: e for e in details}
        self.assertEqual(set(by_date.keys()), {date(2027, 1, 13), date(2027, 1, 22), date(2027, 1, 23)})
        self.assertEqual(by_date[date(2027, 1, 13)].title, "ベビーマッサージ")
        self.assertEqual(by_date[date(2027, 1, 22)].title, "あそぼ~(手型をとろう)")
        self.assertEqual(by_date[date(2027, 1, 23)].title, "節分制作")
        self.assertIs(by_date[date(2027, 1, 22)].requires_reservation, False)
        self.assertIs(by_date[date(2027, 1, 23)].requires_reservation, True)

        # 講師名・電話番号が一切含まれないこと（PII 防止）
        for ev in details:
            blob = f"{ev.title} {ev.summary} {ev.target_age}"
            self.assertNotIn("山田花子", blob)
            self.assertNotIn("佐藤太郎", blob)
            self.assertNotIn("027-265-1955", blob)

    def test_collect_jidokan_pdfs_skips_preview_when_dedicated_month_pdf_exists(self) -> None:
        dec_spans = [
            (55.0, 790.0, "2026年12月"),
            (55.0, 450.0, "クリスマス会"),
            (55.0, 430.0, "12月15日(火)10:30~11:30"),
            (55.0, 415.0, "対象:未就園児親子"),
            (55.0, 260.0, "1月の予定"),
            (55.0, 240.0, "13日(水)大きくなったね(手形)"),
        ]
        jan_spans = [
            (55.0, 790.0, "2027年1月"),
            (55.0, 450.0, "大きくなったね(手形)"),
            (55.0, 430.0, "1月13日(水)10:30~11:30"),
            (55.0, 415.0, "対象:未就園児親子"),
            (55.0, 260.0, "2月の予定"),
            (55.0, 240.0, "9日(火)いっしょに遊ぼう"),
        ]
        html = """
        <table><tr>
          <td>日吉児童館</td>
          <td>
            <a href="/material/files/group/187/hiyoshi812.pdf">12月のおたより(PDF:100KB)</a>
            <a href="/material/files/group/187/hiyoshi91.pdf">1月のおたより(PDF:100KB)</a>
          </td>
        </tr></table>
        """

        def fake_bytes(url: str) -> bytes:
            return b"DEC" if "812" in url else b"JAN"

        def fake_spans(data: bytes):
            return [dec_spans] if data == b"DEC" else [jan_spans]

        with patch("src.collectors.jidokan._http_get_text", return_value=html), \
             patch("src.collectors.jidokan._http_get_bytes", side_effect=fake_bytes), \
             patch("src.collectors.jidokan.extract_pdf_positioned_spans", side_effect=fake_spans):
            raws = collect_jidokan_pdfs(date(2026, 12, 1), date(2027, 2, 28), reference_date=date(2026, 12, 26))

        events = deduplicate_and_merge_events(raws)
        by_date = {e.event_date: e for e in events}
        self.assertEqual(set(by_date.keys()), {date(2026, 12, 15), date(2027, 1, 13), date(2027, 2, 9)})
        # 1月13日は1月号の詳細（時刻あり）が優先され、12月号の1月予定と重複しないこと
        self.assertEqual(by_date[date(2027, 1, 13)].start_time.strftime("%H:%M"), "10:30")
        self.assertTrue(by_date[date(2027, 1, 13)].primary_source_url.endswith("hiyoshi91.pdf"))
        # 市営児童館には前橋市こども子育て公式Instagramが関連リンクとして付与されること
        self.assertIn(
            "https://www.instagram.com/maebashi_kodomo_kosodate/",
            by_date[date(2027, 1, 13)].sub_source_urls,
        )
        # 2月9日は2月号が未公開なので1月号の2月予定プレビューが採用されること
        self.assertIsNone(by_date[date(2027, 2, 9)].start_time)

    def test_age_normalizer_handles_jidokan_expressions(self) -> None:
        r1 = normalize_target_age("首が据わった子〜はいはい")
        self.assertEqual((r1.min_age_months, r1.max_age_months, r1.is_age_ambiguous), (4, 8, False))

        r2 = normalize_target_age("歩ける子")
        self.assertEqual((r2.min_age_months, r2.max_age_months, r2.is_age_ambiguous), (12, None, False))

        r3 = normalize_target_age("首が据わった0歳")
        self.assertEqual((r3.min_age_months, r3.max_age_months, r3.is_age_ambiguous), (4, 11, False))

        r4 = normalize_target_age("市内在学1年生〜4年生")
        self.assertEqual((r4.min_age_months, r4.max_age_months, r4.is_age_ambiguous), (72, 119, False))

    def test_export_events_infers_jidokan_collector_name(self) -> None:
        self.assertEqual(
            infer_collector_names_for_serialized_event(
                {"primarySourceUrl": "https://www.city.maebashi.gunma.jp/material/files/group/187/hiyoshi91.pdf"}
            ),
            ("maebashi_jidokan_pdf",),
        )
        self.assertEqual(
            infer_collector_names_for_serialized_event(
                {"primarySourceUrl": JIDOKAN_LIST_PAGE_URL}
            ),
            ("maebashi_jidokan_pdf",),
        )


if __name__ == "__main__":
    unittest.main()
