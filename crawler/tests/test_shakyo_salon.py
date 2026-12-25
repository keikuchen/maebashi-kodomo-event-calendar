"""
前橋市社会福祉協議会「子育てサロン一覧表」PDF コレクターのユニットテスト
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

from src.collectors.shakyo_salon import (
    ShakyoSalonRow,
    collect_shakyo_kosodate_salon_pdf,
    find_shakyo_salon_pdf_url,
    parse_shakyo_salon_pdf_rows,
)
from src.normalizers.age_normalizer import normalize_target_age
from src.pdf_text import extract_pdf_positioned_spans, extract_pdf_text_pure_python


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

        with patch("src.collectors.shakyo_salon._http_get_text", return_value=sample_html), \
             patch("src.collectors.shakyo_salon._http_get_bytes", return_value=b"%PDF-mock"), \
             patch("src.collectors.shakyo_salon.parse_shakyo_salon_pdf_rows", return_value=sample_rows):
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
        with patch("src.collectors.shakyo_salon._http_get_text", return_value=sample_html), \
             patch("src.collectors.shakyo_salon._http_get_bytes", return_value=b"%PDF-mock"), \
             patch(
                 "src.collectors.shakyo_salon.parse_shakyo_salon_pdf_rows",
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



if __name__ == "__main__":
    unittest.main(verbosity=2)
