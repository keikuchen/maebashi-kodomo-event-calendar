"""
前橋市公式HP（子育て支援センター・児童館・児童文化センター）および
施設公式Instagram（Graph API `business_discovery` 形式）・月刊おたよりPDF抽出モジュール

- `extract_pdf_links_from_html`: 前橋市公式HPのHTMLから添付の「月刊おたよりPDF」等のリンク一覧を抽出
- `CityHpAndInstagramExtractor`: HTMLイベント表、PDFテキスト、Instagram Graph API JSON ペイロードから
  Gemini API（`GEMINI_API_KEY` 設定時）または高精度ルールベース解析（フォールバック）によって
  `list[RawEventRecord]` を生成する。
"""
from __future__ import annotations

from datetime import date
from html.parser import HTMLParser
import json
import os
import re
from typing import Any, Optional
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

from ..facilities import Facility, resolve_facility
from ..models import RawEventRecord, SourceType
from .shakyo_scraper import _ShakyoTableParser, expand_schedule_rule, extract_time_range

DEFAULT_CITY_HP_BASE_URL = "https://www.city.maebashi.gunma.jp"

CITY_HP_TARGET_PAGES: dict[str, str] = {
    "kosodate_shien_centers": "https://www.city.maebashi.gunma.jp/soshiki/kodomo/kodomoshien/gyomu/3/1/39097.html",
    "jidoukan_list": "https://www.city.maebashi.gunma.jp/soshiki/kodomo/kodomoshien/gyomu/3/2/32684.html",
    "jidoubunka_center": "https://www.city.maebashi.gunma.jp/soshiki/kyoiku/jidobunka/suishin/1/1/30678.html",
}


class PdfLink(str):
    """
    `str` 互換でありながら `.url`, `.label`, `.facility_hint_id` 属性および
    辞書アクセス `link["url"]` / `link.get("url")` にも対応するハイブリッド文字列クラス。
    呼び出し側が `list[str]` として扱っても `list[dict]` として扱っても動作する。
    """

    url: str
    label: str
    title: str
    facility_hint_id: Optional[str]

    def __new__(
        cls,
        url: str,
        label: str = "",
        facility_hint_id: Optional[str] = None,
    ) -> PdfLink:
        obj = super().__new__(cls, url)
        obj.url = url
        obj.label = label
        obj.title = label
        obj.facility_hint_id = facility_hint_id
        return obj

    def __getitem__(self, key: Any) -> Any:
        if isinstance(key, str):
            if key in ("url", "href"):
                return self.url
            if key in ("label", "title", "text"):
                return self.label
            if key == "facility_hint_id":
                return self.facility_hint_id
            raise KeyError(key)
        return super().__getitem__(key)

    def get(self, key: str, default: Any = None) -> Any:
        try:
            return self[key]
        except KeyError:
            return default

    def to_dict(self) -> dict[str, Optional[str]]:
        return {
            "url": self.url,
            "label": self.label,
            "facility_hint_id": self.facility_hint_id,
        }


class _AnchorExtractor(HTMLParser):
    """HTML内の `<a href="...">テキスト</a>` をすべて抽出するパーサー"""

    def __init__(self) -> None:
        super().__init__()
        self.anchors: list[tuple[str, str]] = []
        self._current_href: Optional[str] = None
        self._current_text_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        if tag == "a":
            attr_dict = dict(attrs)
            href = attr_dict.get("href")
            if href:
                self._current_href = href.strip()
                self._current_text_parts = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._current_href is not None:
            label = " ".join("".join(self._current_text_parts).split())
            self.anchors.append((self._current_href, label))
            self._current_href = None
            self._current_text_parts = []

    def handle_data(self, data: str) -> None:
        if self._current_href is not None:
            self._current_text_parts.append(data)


def extract_pdf_links_from_html(
    html: str,
    base_url: str = DEFAULT_CITY_HP_BASE_URL,
) -> list[PdfLink]:
    """
    前橋市公式HP（子育て支援センター `39097.html`、児童館 `32684.html`、児童文化センター `30678.html` 等）
    のHTMLから、添付の「月刊おたよりPDF」「行事予定表PDF」等のURLリンク一覧を抽出する。

    戻り値の各要素 `PdfLink` は `str` のサブクラスであるため、URL文字列としてそのまま比較・利用でき、
    同時に `.label` / `["label"]` や `.facility_hint_id` も参照可能。
    """
    if not html:
        return []

    parser = _AnchorExtractor()
    parser.feed(html)

    results: list[PdfLink] = []
    seen_urls: set[str] = set()

    for raw_href, label in parser.anchors:
        # クエリパラメータやフラグメントを除いたパスが .pdf で終わるか判定
        parsed_href = urllib.parse.urlsplit(raw_href)
        if not parsed_href.path.lower().endswith(".pdf"):
            continue

        abs_url = urllib.parse.urljoin(base_url, raw_href)
        if abs_url in seen_urls:
            continue
        seen_urls.add(abs_url)

        fac = resolve_facility(label)
        results.append(
            PdfLink(
                url=abs_url,
                label=label,
                facility_hint_id=fac.id if fac else None,
            )
        )

    return results


def _infer_year_month(
    text: str,
    default_year: Optional[int] = None,
    default_month: Optional[int] = None,
) -> tuple[int, int]:
    """
    テキスト内の『2026年5月』『令和8年5月』『5月号』等の表記から (year, month) を推定する。
    """
    norm = unicodedata.normalize("NFKC", text)
    year = default_year
    month = default_month

    # 西暦表記: 2026年5月 / 2026.5 / 2026/05
    m_west = re.search(r"(20\d{2})\s*[年\./\-]\s*(\d{1,2})\s*月?", norm)
    if m_west:
        if year is None:
            year = int(m_west.group(1))
        if month is None:
            m_val = int(m_west.group(2))
            if 1 <= m_val <= 12:
                month = m_val

    # 和暦表記: 令和8年5月
    if year is None:
        m_reiwa = re.search(r"令和\s*(元|\d{1,2})\s*年\s*(\d{1,2})?\s*月?", norm)
        if m_reiwa:
            r_num = 1 if m_reiwa.group(1) == "元" else int(m_reiwa.group(1))
            year = 2018 + r_num
            if month is None and m_reiwa.group(2):
                m_val = int(m_reiwa.group(2))
                if 1 <= m_val <= 12:
                    month = m_val

    # 月単独表記: 「5月号」「5月のおたより」「5月行事予定」
    if month is None:
        m_month = re.search(r"(\d{1,2})\s*月\s*(?:号|のおたより|だより|行事予定|予定表|カレンダー)", norm)
        if m_month:
            m_val = int(m_month.group(1))
            if 1 <= m_val <= 12:
                month = m_val

    today = date.today()
    return (year or today.year, month or today.month)


def _clean_event_title(raw_line: str) -> str:
    """日付・時刻・予約表記等を除いたクリーンなイベントタイトルを抽出する"""
    title = unicodedata.normalize("NFKC", raw_line)
    # 先頭の箇条書き記号を除去
    title = re.sub(r"^[\s・●◯○◆◇■□▶▷★☆\-－\*]+", "", title)
    # 日付表記を除去 (例: 2026年5月12日(火), 5/12（火）, 12日(火))
    title = re.sub(
        r"^(?:20\d{2}\s*[年/\-\.]\s*)?(?:\d{1,2}\s*[月/\-\.]\s*)?\d{1,2}\s*日?\s*(?:[\(（][月火水木金土日祝・]+[\)）])?\s*",
        "",
        title,
    )
    # 時刻表記を除去
    title = re.sub(
        r"^(?:午前|午後)?\s*\d{1,2}\s*(?::|時)\s*(?:\d{1,2}\s*分?|半)?\s*(?:[~～〜\-から]\s*(?:午前|午後)?\s*\d{1,2}\s*(?::|時)\s*(?:\d{1,2}\s*分?|半)?)?\s*",
        "",
        title,
    )
    # 括弧内の「要予約」「予約不要」「対象：...」等をタイトル末尾から分離
    title = re.sub(r"[\(（【\[](?:要予約|予約不要|申込不要|事前予約制|当日受付|雨天中止).*?[\)）】\]]", "", title)
    # 「『〇〇』」や「「〇〇」」がある場合、または区切り文字の前までを取得
    title = re.split(r"\s+(?:対象|場所|会場|定員|持ち物|内容)\s*[:：]", title)[0]
    return title.strip(" 　・/／:：-")


# オフライン・テスト用の前橋市HP/おたよりPDF＆Instagramシードデータ
SAMPLE_CITY_HP_HTML = """
<!DOCTYPE html>
<html lang="ja">
<head><title>前橋市子育て支援センター・児童館・児童文化センター月間予定</title></head>
<body>
  <h1>令和8年5月 子育て支援センター・児童館・児童文化センター おたより・イベント一覧</h1>
  <div class="pdf-links">
    <ul>
      <li><a href="/material/files/group/50/hiyoshi_jidoukan_202605.pdf">日吉児童館だより 5月号 (PDFファイル: 412KB)</a></li>
      <li><a href="/material/files/group/50/daini_oyakonohiroba_202605.pdf">第二保育所子育て支援センター「おやこのひろば」5月号 (PDFファイル: 380KB)</a></li>
      <li><a href="https://www.city.maebashi.gunma.jp/material/files/group/88/jidoubunka_202605.pdf">前橋市児童文化センター わくわく通信5月号 (PDFファイル: 890KB)</a></li>
    </ul>
  </div>
  <table class="event-table">
    <tr>
      <th>開催日</th>
      <th>時間</th>
      <th>イベント名</th>
      <th>会場</th>
      <th>対象</th>
      <th>内容・申込</th>
    </tr>
    <tr>
      <td>2026年5月10日（日）</td>
      <td>11:00〜11:45</td>
      <td>こどもの日プラネタリウム特別投影「春の星座と宇宙の旅」</td>
      <td>前橋市児童文化センター</td>
      <td>幼児〜小学生と保護者</td>
      <td>季節の星座解説とアニメーション番組の投影。当日受付（予約不要）。</td>
    </tr>
    <tr>
      <td>2026年5月14日（木）</td>
      <td>10:30〜11:15</td>
      <td>ベビーマッサージ＆身体測定</td>
      <td>前橋市立第二保育所（おやこのひろば）</td>
      <td>生後2ヶ月〜1歳未満の赤ちゃんと保護者</td>
      <td>オイルを使わないふれあいベビーマッサージと身長・体重測定。要予約（先着10組）。</td>
    </tr>
    <tr>
      <td>2026年5月20日（水）</td>
      <td>10:30〜11:30</td>
      <td>えほんとリトミックのひろば</td>
      <td>日吉児童館</td>
      <td>0歳〜3歳の乳幼児と保護者</td>
      <td>ピアノに合わせたリズム遊びと大型絵本の読み聞かせ。予約不要。</td>
    </tr>
    <tr>
      <td>2026年5月23日（土）</td>
      <td>10:00〜11:30</td>
      <td>わくわく工作教室「牛乳パックでびっくり箱をつくろう」</td>
      <td>朝倉児童館</td>
      <td>3歳〜小学生（未就学児は保護者同伴）</td>
      <td>牛乳パックと輪ゴムを使って飛び出すおもちゃを作ります。要事前予約。</td>
    </tr>
  </table>
</body>
</html>
"""

SAMPLE_INSTAGRAM_GRAPH_JSON: dict[str, Any] = {
    "business_discovery": {
        "username": "maebashi_jidoubunka",
        "name": "前橋市児童文化センター【公式】",
        "media": {
            "data": [
                {
                    "id": "18000000000000001",
                    "timestamp": "2026-05-01T09:00:00+0900",
                    "permalink": "https://www.instagram.com/p/C_jidoubunka01/",
                    "caption": (
                        "【5月のイベント案内🌟前橋市児童文化センター】\n"
                        "2026年5月10日(日) 11:00〜11:45 こどもの日プラネタリウム特別投影「春の星座と宇宙の旅」\n"
                        "対象：幼児〜小学生と保護者（予約不要）\n"
                        "2026年5月17日(日) 13:30〜14:30 おやこ科学実験ショー「空気砲であそぼう」\n"
                        "対象：4歳〜小学生と保護者（予約不要）\n"
                        "#前橋市 #前橋子育て #児童文化センター"
                    ),
                },
            ]
        },
    },
    "additional_accounts": [
        {
            "business_discovery": {
                "username": "daini_oyakonohiroba",
                "name": "第二保育所 おやこのひろば",
                "media": {
                    "data": [
                        {
                            "id": "18000000000000002",
                            "timestamp": "2026-05-02T10:00:00+0900",
                            "permalink": "https://www.instagram.com/p/C_daini01/",
                            "caption": (
                                "🌸第二保育所おやこのひろば 2026年5月予定🌸\n"
                                "5月14日(木) 10:30〜11:15 ベビーマッサージ＆身体測定（対象：0歳児と保護者・要予約）\n"
                                "5月26日(火) 10:00〜11:00 5月生まれのお誕生会＆手形アート制作（対象：未就園児親子・予約不要）"
                            ),
                        }
                    ]
                },
            }
        },
        {
            "business_discovery": {
                "username": "maebashi_asuka",
                "name": "前橋すくすくこども館（あすか）",
                "media": {
                    "data": [
                        {
                            "id": "18000000000000003",
                            "timestamp": "2026-05-03T10:00:00+0900",
                            "permalink": "https://www.instagram.com/p/C_asuka01/",
                            "caption": (
                                "前橋すくすくこども館 2026年5月のお知らせです✨\n"
                                "5月19日(火) 10:30〜11:15 親子ふれあい体操＆パラバルーンあそび（対象：1歳〜3歳児と保護者・予約不要）"
                            ),
                        }
                    ]
                },
            }
        },
    ],
}


class CityHpAndInstagramExtractor:
    """
    前橋市公式HP（HTMLイベント表・おたよりPDFテキスト）および
    Instagram Graph API (`business_discovery`) JSON ペイロードから
    `list[RawEventRecord]` を抽出するエクストラクタ。

    環境変数 `GEMINI_API_KEY` が設定されている場合は Gemini REST API による構造化抽出を試行し、
    未設定時や通信エラー時は標準ライブラリによるルールベース解析にフォールバックする。
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        use_gemini: bool = True,
        timeout: int = 12,
    ) -> None:
        self.api_key = api_key if api_key is not None else os.environ.get("GEMINI_API_KEY")
        self.use_gemini = use_gemini and bool(self.api_key)
        self.timeout = timeout

    def _call_gemini_structured_extract(
        self,
        raw_text: str,
        default_year: int,
        default_month: int,
        default_venue: str,
    ) -> Optional[list[dict[str, Any]]]:
        """Gemini REST API を呼び出してテキストからイベントJSON配列を抽出する"""
        if not self.use_gemini or not self.api_key:
            return None

        endpoint = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"gemini-2.5-flash:generateContent?key={urllib.parse.quote(self.api_key)}"
        )
        prompt = (
            f"以下の前橋市の子育て施設のおたより・投稿テキスト（基準年月: {default_year}年{default_month}月、"
            f"基準施設名: {default_venue or '前橋市内子育て施設'}）から開催イベントを抽出し、"
            "JSON配列として出力してください。\n"
            "各要素のキー: title (str), event_date (YYYY-MM-DD), start_time (HH:MM or null), "
            "end_time (HH:MM or null), venue_name (str), target_age (str), description (str), "
            "requires_reservation (bool or null), is_cancelled (bool)\n\n"
            f"テキスト:\n{raw_text}"
        )
        body = json.dumps(
            {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json"},
            }
        ).encode("utf-8")

        req = urllib.request.Request(
            endpoint,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                resp_data = json.loads(resp.read().decode("utf-8", errors="replace"))
            candidates = resp_data.get("candidates", [])
            if not candidates:
                return None
            text_part = (
                candidates[0]
                .get("content", {})
                .get("parts", [{}])[0]
                .get("text", "")
            )
            parsed = json.loads(text_part)
            if isinstance(parsed, list):
                return parsed
            if isinstance(parsed, dict) and isinstance(parsed.get("events"), list):
                return parsed["events"]
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, KeyError, IndexError):
            return None
        return None

    def _records_from_gemini_items(
        self,
        items: list[dict[str, Any]],
        source_type: SourceType,
        source_url: str,
        default_venue: str,
        facility: Optional[Facility],
    ) -> list[RawEventRecord]:
        records: list[RawEventRecord] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "").strip()
            date_str = str(item.get("event_date") or "").strip()
            if not title or not date_str:
                continue
            try:
                parts = [int(p) for p in date_str.split("-")]
                ev_date = date(parts[0], parts[1], parts[2])
            except (ValueError, IndexError):
                continue

            venue = str(item.get("venue_name") or default_venue or "").strip()
            resolved = facility or resolve_facility(venue)
            records.append(
                RawEventRecord(
                    source_type=source_type,
                    source_url=source_url,
                    raw_title=title,
                    event_date=ev_date,
                    raw_venue_name=venue or (resolved.official_name if resolved else "前橋市内子育て施設"),
                    raw_start_time=item.get("start_time"),
                    raw_end_time=item.get("end_time"),
                    raw_description=str(item.get("description") or title),
                    raw_target_age=str(item.get("target_age") or "乳幼児と保護者"),
                    raw_categories=["子育て支援", "おたより"],
                    requires_reservation=item.get("requires_reservation"),
                    address=resolved.address if resolved and resolved.address else None,
                    is_cancelled=bool(item.get("is_cancelled", False)),
                    facility_hint_id=resolved.id if resolved else None,
                )
            )
        return records

    def _rule_based_extract_text(
        self,
        text: str,
        source_type: SourceType,
        source_url: str,
        venue_name: str = "",
        year: Optional[int] = None,
        month: Optional[int] = None,
        facility_hint_id: Optional[str] = None,
        instagram_username: Optional[str] = None,
    ) -> list[RawEventRecord]:
        """
        PDFテキストまたはInstagramキャプションからルールベースで行ごとのイベントを抽出する。
        """
        if not text or not text.strip():
            return []

        inferred_year, inferred_month = _infer_year_month(
            text, default_year=year, default_month=month
        )
        facility = resolve_facility(
            venue_name or text[:120],
            hint_id=facility_hint_id,
            instagram_username=instagram_username,
        )
        effective_venue = (
            venue_name
            or (facility.official_name if facility else "")
            or "前橋市内子育て支援施設"
        )

        # Gemini API が有効な場合はまず構造化抽出を試行
        gemini_items = self._call_gemini_structured_extract(
            text, inferred_year, inferred_month, effective_venue
        )
        if gemini_items:
            gemini_records = self._records_from_gemini_items(
                gemini_items, source_type, source_url, effective_venue, facility
            )
            if gemini_records:
                return gemini_records

        norm_text = unicodedata.normalize("NFKC", text)
        lines = [ln.strip() for ln in norm_text.splitlines() if ln.strip()]

        records: list[RawEventRecord] = []
        # 日付行パターン:
        # 1) "2026年5月10日(日) ..." / "5月14日(木) ..." / "5/14(木) ..."
        # 2) "14日(木) 10:30〜11:15 ..."
        line_date_pattern = re.compile(
            r"(?:(20\d{2})\s*[年/\-\.]\s*)?(?:(\d{1,2})\s*[月/\-\.]\s*)?(\d{1,2})\s*日?\s*(?:[\(（][月火水木金土日祝・]+[\)）])"
            r"|(?:(20\d{2})\s*[年/\-\.]\s*)(\d{1,2})\s*[月/\-\.]\s*(\d{1,2})\s*日?"
            r"|(?<!\d)(\d{1,2})\s*月\s*(\d{1,2})\s*日"
        )

        last_target_age = ""
        for idx, line in enumerate(lines):
            # もし行が「対象：...」だけの補足行で、直前にイベントがある場合は直前のレコードに反映
            if re.match(r"^(?:対象|対象年齢|定員|場所|会場|申込)\s*[:：]", line):
                if records:
                    prev = records[-1]
                    if line.startswith("対象"):
                        prev.raw_target_age = re.sub(r"^対象(?:年齢)?\s*[:：]\s*", "", line).strip()
                    if "要予約" in line or "事前予約" in line:
                        prev.requires_reservation = True
                    elif "予約不要" in line or "申込不要" in line:
                        prev.requires_reservation = False
                    prev.raw_description = f"{prev.raw_description} / {line}"
                continue

            m = line_date_pattern.search(line)
            if not m:
                # 「毎月第2水曜日 ...」のような定期ルール行にも対応
                expanded = expand_schedule_rule(line, inferred_year, inferred_month)
                if expanded:
                    title = _clean_event_title(line) or "定例子育てイベント"
                    for ev_date, st, ed in expanded:
                        records.append(
                            RawEventRecord(
                                source_type=source_type,
                                source_url=source_url,
                                raw_title=title,
                                event_date=ev_date,
                                raw_venue_name=effective_venue,
                                raw_start_time=st,
                                raw_end_time=ed,
                                raw_description=line,
                                raw_target_age=last_target_age or "乳幼児と保護者",
                                raw_categories=["子育て支援", "おたより"],
                                requires_reservation=(
                                    True
                                    if "要予約" in line
                                    else (False if "予約不要" in line else None)
                                ),
                                address=facility.address if facility and facility.address else None,
                                is_cancelled="中止" in line,
                                facility_hint_id=facility.id if facility else facility_hint_id,
                            )
                        )
                continue

            g = m.groups()
            if g[2] is not None:
                ev_y = int(g[0]) if g[0] else inferred_year
                ev_m = int(g[1]) if g[1] else inferred_month
                ev_d = int(g[2])
            elif g[5] is not None:
                ev_y = int(g[3]) if g[3] else inferred_year
                ev_m = int(g[4])
                ev_d = int(g[5])
            else:
                ev_y = inferred_year
                ev_m = int(g[6])
                ev_d = int(g[7])

            try:
                ev_date = date(ev_y, ev_m, ev_d)
            except ValueError:
                continue

            start_time, end_time = extract_time_range(line)
            # 日付マッチ箇所以降の文字列からタイトルを抽出
            after_date = line[m.end() :].strip()
            title = _clean_event_title(after_date) or _clean_event_title(line)
            if not title or len(title) <= 1:
                # 次の行にタイトルがある場合
                if idx + 1 < len(lines) and not line_date_pattern.search(lines[idx + 1]):
                    title = _clean_event_title(lines[idx + 1])
                if not title:
                    continue

            # 対象年齢の抽出
            target_age = "乳幼児と保護者"
            m_target = re.search(r"対象\s*[:：]\s*([^・\)）\n]+)", line)
            if m_target:
                target_age = m_target.group(1).strip()
            else:
                for kw in ("0歳児と保護者", "未就園児親子", "未就学児", "乳幼児", "幼児〜小学生"):
                    if kw in line:
                        target_age = kw
                        break

            req_res: Optional[bool] = None
            if any(w in line for w in ("要予約", "要事前予約", "事前申込")):
                req_res = True
            elif any(w in line for w in ("予約不要", "申込不要", "当日受付")):
                req_res = False

            line_fac = facility or resolve_facility(line)
            records.append(
                RawEventRecord(
                    source_type=source_type,
                    source_url=source_url,
                    raw_title=title,
                    event_date=ev_date,
                    raw_venue_name=effective_venue,
                    raw_start_time=start_time,
                    raw_end_time=end_time,
                    raw_description=line,
                    raw_target_age=target_age,
                    raw_categories=["子育て支援", "おたより"],
                    requires_reservation=req_res,
                    address=line_fac.address if line_fac and line_fac.address else None,
                    is_cancelled="中止" in line,
                    facility_hint_id=line_fac.id if line_fac else facility_hint_id,
                )
            )

        return records

    def extract_from_pdf_text(
        self,
        pdf_text: str,
        source_url: str = DEFAULT_CITY_HP_BASE_URL,
        venue_name: str = "",
        year: Optional[int] = None,
        month: Optional[int] = None,
        facility_hint_id: Optional[str] = None,
    ) -> list[RawEventRecord]:
        """月刊おたよりPDFから抽出されたテキストを解析し `list[RawEventRecord]` に変換する"""
        return self._rule_based_extract_text(
            text=pdf_text,
            source_type=SourceType.MAEBASHI_CITY_HP,
            source_url=source_url,
            venue_name=venue_name,
            year=year,
            month=month,
            facility_hint_id=facility_hint_id,
        )

    def extract_from_instagram_caption(
        self,
        caption: str,
        username: str = "",
        permalink: str = "https://www.instagram.com/",
        timestamp: Optional[str] = None,
        default_year: Optional[int] = None,
        default_month: Optional[int] = None,
    ) -> list[RawEventRecord]:
        """Instagramの単一投稿キャプションから `list[RawEventRecord]` を抽出する"""
        ts_year = default_year
        ts_month = default_month
        if timestamp and (ts_year is None or ts_month is None):
            m_ts = re.match(r"(20\d{2})-(\d{2})", timestamp)
            if m_ts:
                ts_year = ts_year or int(m_ts.group(1))
                ts_month = ts_month or int(m_ts.group(2))

        fac = resolve_facility("", instagram_username=username)
        venue = fac.official_name if fac else ""

        return self._rule_based_extract_text(
            text=caption,
            source_type=SourceType.INSTAGRAM,
            source_url=permalink or "https://www.instagram.com/",
            venue_name=venue,
            year=ts_year,
            month=ts_month,
            facility_hint_id=fac.id if fac else None,
            instagram_username=username,
        )

    def extract_from_instagram_json(
        self,
        payload: dict[str, Any] | list[dict[str, Any]] | str,
        default_year: Optional[int] = None,
        default_month: Optional[int] = None,
    ) -> list[RawEventRecord]:
        """
        Instagram Graph API (`business_discovery`) 形式のJSONペイロードを解析し、
        `list[RawEventRecord]` に変換する。
        """
        if isinstance(payload, str):
            data = json.loads(payload)
        else:
            data = payload

        records: list[RawEventRecord] = []

        def _process_discovery_node(node: dict[str, Any]) -> None:
            bd = node.get("business_discovery", node)
            if not isinstance(bd, dict):
                return
            username = str(bd.get("username") or node.get("username") or "")
            name = str(bd.get("name") or "")
            media_obj = bd.get("media", {})
            if isinstance(media_obj, dict):
                media_list = media_obj.get("data", [])
            elif isinstance(media_obj, list):
                media_list = media_obj
            elif isinstance(bd.get("data"), list):
                media_list = bd["data"]
            elif "caption" in bd:
                media_list = [bd]
            else:
                media_list = []

            for post in media_list:
                if not isinstance(post, dict):
                    continue
                caption = str(post.get("caption") or "")
                if not caption:
                    continue
                permalink = str(
                    post.get("permalink")
                    or post.get("media_url")
                    or (f"https://www.instagram.com/{username}/" if username else "https://www.instagram.com/")
                )
                timestamp = str(post.get("timestamp") or "")
                post_user = str(post.get("username") or username)
                extracted = self.extract_from_instagram_caption(
                    caption=caption,
                    username=post_user,
                    permalink=permalink,
                    timestamp=timestamp,
                    default_year=default_year,
                    default_month=default_month,
                )
                if name and not username:
                    for r in extracted:
                        if r.raw_venue_name == "前橋市内子育て支援施設":
                            r.raw_venue_name = name
                records.extend(extracted)

        if isinstance(data, dict):
            _process_discovery_node(data)
            for extra in data.get("additional_accounts", []):
                if isinstance(extra, dict):
                    _process_discovery_node(extra)
        elif isinstance(data, list):
            for item in data:
                if isinstance(item, dict):
                    _process_discovery_node(item)

        return records

    def extract_from_html(
        self,
        html: str,
        source_url: str = CITY_HP_TARGET_PAGES["kosodate_shien_centers"],
        year: Optional[int] = None,
        month: Optional[int] = None,
    ) -> list[RawEventRecord]:
        """前橋市公式HPのHTML内のイベント表 (`<table>`) から `list[RawEventRecord]` を抽出する"""
        if not html:
            return []

        inferred_year, inferred_month = _infer_year_month(html, default_year=year, default_month=month)
        parser = _ShakyoTableParser()
        parser.feed(html)

        records: list[RawEventRecord] = []
        for row in parser.rows:
            if len(row) < 3:
                continue
            joined = " ".join(row)
            if "開催日" in joined and "イベント" in joined:
                continue

            # 行のどこかに日付があるか確認
            ev_date: Optional[date] = None
            for cell in row:
                norm_c = unicodedata.normalize("NFKC", cell)
                m_full = re.search(
                    r"(20\d{2})\s*[年/\-\.]\s*(\d{1,2})\s*[月/\-\.]\s*(\d{1,2})", norm_c
                )
                if m_full:
                    try:
                        ev_date = date(
                            int(m_full.group(1)), int(m_full.group(2)), int(m_full.group(3))
                        )
                        break
                    except ValueError:
                        pass
                m_md = re.search(r"(\d{1,2})\s*[月/]\s*(\d{1,2})\s*日?", norm_c)
                if m_md:
                    try:
                        ev_date = date(inferred_year, int(m_md.group(1)), int(m_md.group(2)))
                        break
                    except ValueError:
                        pass
            if ev_date is None:
                continue

            start_time, end_time = extract_time_range(joined)
            # カラム構成: [開催日, 時間, イベント名, 会場, 対象, 内容] または [開催日, イベント名, 会場, 内容]
            title = row[2] if len(row) >= 4 and re.search(r"\d", row[1]) else row[1]
            venue_name = row[3] if len(row) >= 4 else "前橋市内児童館・子育て支援センター"
            target_age = row[4] if len(row) >= 5 else "乳幼児と保護者"
            description = row[5] if len(row) >= 6 else joined

            facility = resolve_facility(venue_name) or resolve_facility(title)
            req_res: Optional[bool] = None
            if any(w in joined for w in ("要予約", "要事前予約", "事前申込")):
                req_res = True
            elif any(w in joined for w in ("予約不要", "申込不要", "当日受付")):
                req_res = False

            records.append(
                RawEventRecord(
                    source_type=SourceType.MAEBASHI_CITY_HP,
                    source_url=source_url,
                    raw_title=title.strip(),
                    event_date=ev_date,
                    raw_venue_name=venue_name.strip(),
                    raw_start_time=start_time,
                    raw_end_time=end_time,
                    raw_description=description.strip(),
                    raw_target_age=target_age.strip(),
                    raw_categories=["前橋市公式", "子育て支援センター・児童館"],
                    requires_reservation=req_res,
                    address=facility.address if facility and facility.address else None,
                    is_cancelled="中止" in joined,
                    facility_hint_id=facility.id if facility else None,
                )
            )

        return records

    def get_seed_records(
        self,
        year: Optional[int] = None,
        month: Optional[int] = None,
    ) -> list[RawEventRecord]:
        """
        前橋市公式HPサンプルHTMLおよびInstagram Graph APIサンプルJSONの両方から
        `RawEventRecord` リストを生成して返す（重複イベントの名寄せ検証にも対応）。
        """
        hp_records = self.extract_from_html(SAMPLE_CITY_HP_HTML, year=year, month=month)
        ig_records = self.extract_from_instagram_json(
            SAMPLE_INSTAGRAM_GRAPH_JSON, default_year=year, default_month=month
        )
        combined = hp_records + ig_records
        if year is not None and month is not None:
            for r in combined:
                day = min(r.event_date.day, 28)
                r.event_date = date(year, month, day)
        return combined

    def fetch_events(
        self,
        year: Optional[int] = None,
        month: Optional[int] = None,
        html: Optional[str] = None,
        instagram_json: Optional[dict[str, Any] | list[dict[str, Any]] | str] = None,
        use_seed_fallback: bool = True,
        use_live: bool = False,
    ) -> list[RawEventRecord]:
        """前橋市公式HPおよびInstagramからイベント一覧を取得する"""
        records: list[RawEventRecord] = []
        if html is not None:
            records.extend(self.extract_from_html(html, year=year, month=month))
        if instagram_json is not None:
            records.extend(
                self.extract_from_instagram_json(
                    instagram_json, default_year=year, default_month=month
                )
            )
        if records or (html is not None or instagram_json is not None):
            return records

        if use_live:
            # ライブHTTP取得試行
            for page_url in CITY_HP_TARGET_PAGES.values():
                try:
                    req = urllib.request.Request(
                        page_url,
                        headers={"User-Agent": "MaebashiKosodateBot/1.0 (+https://example.org)"},
                    )
                    with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                        charset = resp.headers.get_content_charset() or "utf-8"
                        live_html = resp.read().decode(charset, errors="replace")
                    records.extend(
                        self.extract_from_html(live_html, source_url=page_url, year=year, month=month)
                    )
                except (urllib.error.URLError, TimeoutError, OSError):
                    continue

        if records:
            return records
        if use_seed_fallback:
            return self.get_seed_records(year=year, month=month)
        return []
