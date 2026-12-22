"""
まえばしイベント情報サイト「igoo (イグー)」(https://www.igoo.info/) スクレイパー

igoo は前橋市内のまちなか全般のイベントを扱うローカルメディアであるため、
大人向けの飲酒イベント・婚活・ビジネスセミナー等を除外し、
子育て・親子・キッズ向けイベント（および全年齢対象のマルシェ・文化イベント等）のみを抽出する。
WordPress REST API JSON と HTML カレンダーの両方のパースに対応する。
"""
from __future__ import annotations

from datetime import date
from html.parser import HTMLParser
import json
import re
from typing import Any, Optional
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

from ..facilities import resolve_facility
from ..models import RawEventRecord, SourceType
from .shakyo_scraper import extract_time_range

DEFAULT_IGOO_BASE_URL = "https://www.igoo.info/"
DEFAULT_IGOO_WP_API_URL = "https://www.igoo.info/wp-json/wp/v2/posts?per_page=30&_embed"

# 大人向け・子育て不適合イベントの除外キーワード
ADULT_EXCLUSION_KEYWORDS: tuple[str, ...] = (
    # 飲酒・ナイトライフ関連
    "飲み放題",
    "日本酒",
    "ワイン会",
    "ワインパーティー",
    "クラフトビール",
    "ビアガーデン",
    "ビール祭",
    "居酒屋",
    "スナック",
    "ナイトクラブ",
    "クラブイベント",
    "角打ち",
    "利き酒",
    "酒蔵",
    "泥酔",
    "アルコール",
    "barイベント",
    "夜の街",
    "カキ小屋",
    "牡蠣小屋",
    "牡蠣奉行",
    "オイスター",
    "生牡蠣",
    "はしご酒",
    "飲み歩き",
    "ちょい飲み",
    "屋台村",
    "忘年会",
    "大忘年会",
    # 出会い・年齢制限関連
    "婚活",
    "街コン",
    "合コン",
    "相席",
    "恋活",
    "20歳以上",
    "18歳以上",
    "成人限定",
    "大人限定",
    "未成年不可",
    "お子様連れ不可",
    # ビジネス・投資・専門セミナー関連
    "ビジネスセミナー",
    "経営者セミナー",
    "経営戦略",
    "起業セミナー",
    "創業塾",
    "異業種交流会",
    "名刺交換会",
    "不動産投資",
    "投資セミナー",
    "資産運用セミナー",
    "確定申告セミナー",
    "法人向け",
    "就活セミナー",
    "採用説明会",
    "btob",
    # ギャンブル等
    "麻雀大会",
    "パチンコ",
    "競輪予想",
)

# 明確に子ども・親子・子育て向けのキーワード
CHILD_DIRECT_KEYWORDS: tuple[str, ...] = (
    "子育て",
    "親子",
    "子ども",
    "子供",
    "こども",
    "キッズ",
    "ベビー",
    "赤ちゃん",
    "乳幼児",
    "幼児",
    "未就学",
    "未就園",
    "小学生",
    "ファミリー",
    "家族",
    "ママ",
    "パパ",
    "妊婦",
    "マタニティ",
    "絵本",
    "読み聞かせ",
    "おはなし会",
    "プラネタリウム",
    "人形劇",
    "パネルシアター",
    "手形",
    "足形",
    "リトミック",
    "ベビーマッサージ",
    "児童館",
    "児童文化センター",
    "子育てひろば",
    "るなぱあく",
    "水遊び",
    "縁日",
)

# 全年齢対象のマルシェ・地域文化・体験イベントキーワード
ALL_AGES_CULTURAL_KEYWORDS: tuple[str, ...] = (
    "マルシェ",
    "マーケット",
    "朝市",
    "フリーマーケット",
    "フェス",
    "フェスティバル",
    "まつり",
    "祭り",
    "花火",
    "イルミネーション",
    "ワークショップ",
    "工作",
    "ものづくり",
    "クラフト",
    "ハンドメイド",
    "体験",
    "コンサート",
    "音楽会",
    "吹奏楽",
    "オーケストラ",
    "キッチンカー",
    "スタンプラリー",
    "公園",
    "イベント広場",
    "全年齢",
    "どなたでも",
    "入場無料",
)


def _strip_html_tags(text: str) -> str:
    """HTMLタグを除去し空白を正規化する"""
    cleaned = re.sub(r"<[^>]+>", " ", text)
    cleaned = (
        cleaned.replace("&nbsp;", " ")
        .replace("&amp;", "&")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&quot;", '"')
        .replace("&#8211;", "-")
    )
    return " ".join(cleaned.split())


def is_child_friendly_event(
    title: str,
    description: str,
    categories: list[str],
) -> bool:
    """
    igoo のイベント情報（タイトル・説明文・カテゴリ一覧）を検査し、
    子育て世代・親子向けイベント（または全年齢対象のマルシェ・文化イベント等）であれば True、
    大人向けの飲酒イベント・婚活・ビジネスセミナー等であれば False を返す。
    """
    combined_raw = " ".join([title or "", description or "", " ".join(categories or [])])
    norm = unicodedata.normalize("NFKC", combined_raw).lower()

    if not norm.strip():
        return False

    # 1. 大人向け除外キーワードが含まれている場合は即座に除外
    for ng_word in ADULT_EXCLUSION_KEYWORDS:
        if ng_word.lower() in norm:
            return False

    # 2. 子ども・親子・子育て直接キーワードが含まれていれば通過
    for ok_word in CHILD_DIRECT_KEYWORDS:
        if ok_word.lower() in norm:
            return True

    # 3. 全年齢対象のマルシェ・文化イベント・ワークショップ等が含まれていれば通過
    for cultural_word in ALL_AGES_CULTURAL_KEYWORDS:
        if cultural_word.lower() in norm:
            return True

    return False


def _extract_date_from_text(
    text: str,
    default_year: Optional[int] = None,
) -> Optional[date]:
    """テキストから開催日 (YYYY-MM-DD, YYYY/MM/DD, YYYY年M月D日, M月D日) を抽出する"""
    norm = unicodedata.normalize("NFKC", text)

    # YYYY-MM-DD / YYYY/MM/DD / YYYY.MM.DD / YYYY年M月D日
    m_full = re.search(r"(20\d{2})\s*[年/\-\.]\s*(\d{1,2})\s*[月/\-\.]\s*(\d{1,2})\s*日?", norm)
    if m_full:
        try:
            return date(int(m_full.group(1)), int(m_full.group(2)), int(m_full.group(3)))
        except ValueError:
            pass

    # M月D日 (default_year がある場合)
    if default_year is not None:
        m_md = re.search(r"(\d{1,2})\s*月\s*(\d{1,2})\s*日", norm)
        if m_md:
            try:
                return date(default_year, int(m_md.group(1)), int(m_md.group(2)))
            except ValueError:
                pass

    return None


def _extract_venue_from_text(text: str) -> str:
    """本文テキストから『会場：〇〇』『場所：〇〇』を抽出する"""
    norm = unicodedata.normalize("NFKC", text)
    m = re.search(r"(?:会場|場所|開催場所)\s*[:：]\s*([^\n\r。、/／]+)", norm)
    if m:
        return m.group(1).strip()
    return "前橋市内（まちなか）"


def _extract_target_age_from_text(text: str) -> str:
    """本文テキストから『対象：〇〇』や対象年齢表記を抽出する"""
    norm = unicodedata.normalize("NFKC", text)
    m = re.search(r"(?:対象|対象年齢|参加対象)\s*[:：]\s*([^\n\r。]+)", norm)
    if m:
        return m.group(1).strip()
    for kw in ("未就学児", "乳幼児", "小学生以下", "親子", "どなたでも", "全年齢"):
        if kw in norm:
            return kw
    return "どなたでも（親子参加可）"


class _IgooHtmlCalendarParser(HTMLParser):
    """
    igoo のHTMLイベント一覧・カレンダー要素 (`<article>`, `<div class="...event...">`, `<tr>`, `<li>`)
    からイベントブロックを抽出する軽量HTMLパーサー
    """

    def __init__(self) -> None:
        super().__init__()
        self.items: list[dict[str, Any]] = []
        self._in_block = False
        self._block_tag = ""
        self._block_depth = 0
        self._current_text_parts: list[str] = []
        self._current_links: list[str] = []
        self._current_title_parts: list[str] = []
        self._in_heading = False
        self._current_categories: list[str] = []
        self._in_category = False
        self._current_data_attrs: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        attr_dict = {k: (v or "") for k, v in attrs}
        cls_str = attr_dict.get("class", "").lower()

        is_event_container = (
            tag == "article"
            or (
                tag in ("div", "li", "tr")
                and any(
                    k in cls_str
                    for k in ("event", "post-item", "calendar-item", "igoo-item", "entry")
                )
            )
        )

        if not self._in_block and is_event_container:
            self._in_block = True
            self._block_tag = tag
            self._block_depth = 1
            self._current_text_parts = []
            self._current_links = []
            self._current_title_parts = []
            self._current_categories = []
            self._current_data_attrs = {
                k: v for k, v in attr_dict.items() if k.startswith("data-")
            }
            return

        if self._in_block:
            if tag == self._block_tag:
                self._block_depth += 1
            if tag in ("h1", "h2", "h3", "h4") or "title" in cls_str:
                self._in_heading = True
            if "cat" in cls_str or "tag" in cls_str or "badge" in cls_str:
                self._in_category = True
            if tag == "a" and attr_dict.get("href"):
                self._current_links.append(attr_dict["href"])
            if tag == "time" and attr_dict.get("datetime"):
                self._current_data_attrs["datetime"] = attr_dict["datetime"]

    def handle_endtag(self, tag: str) -> None:
        if not self._in_block:
            return
        if tag in ("h1", "h2", "h3", "h4"):
            self._in_heading = False
        if self._in_category and tag in ("span", "a", "li", "div"):
            self._in_category = False

        if tag == self._block_tag:
            self._block_depth -= 1
            if self._block_depth <= 0:
                full_text = " ".join("".join(self._current_text_parts).split())
                title_text = " ".join("".join(self._current_title_parts).split())
                if full_text:
                    self.items.append(
                        {
                            "title": title_text,
                            "text": full_text,
                            "links": list(self._current_links),
                            "categories": [
                                c.strip() for c in self._current_categories if c.strip()
                            ],
                            "data_attrs": dict(self._current_data_attrs),
                        }
                    )
                self._in_block = False

    def handle_data(self, data: str) -> None:
        if not self._in_block:
            return
        self._current_text_parts.append(data)
        if self._in_heading:
            self._current_title_parts.append(data)
        if self._in_category:
            self._current_categories.append(data)


# オフライン実行・テスト用のigooイベントシードデータ
IGOO_EVENT_SEEDS: tuple[dict[str, Any], ...] = (
    {
        "title": "まえばし親子マルシェ＆キッズワークショップ in 中央イベント広場",
        "event_date": "2026-05-16",
        "start_time": "10:00",
        "end_time": "15:00",
        "venue": "前橋中央イベント広場",
        "address": "前橋市千代田町二丁目8番21号",
        "categories": ["マルシェ", "親子イベント", "ワークショップ"],
        "description": "木工工作や手形アートなどの子ども向け体験ブースとキッチンカーが集まる屋外マルシェ。ベビーカーでも安心して来場できます。予約不要・入場無料。",
        "target_age": "どなたでも（子育て中の親子歓迎）",
        "url": "https://www.igoo.info/events/maebashi-oyako-marche/",
        "requires_reservation": False,
    },
    {
        "title": "前橋公園 青空おはなし会＆シャボン玉あそび",
        "event_date": "2026-05-24",
        "start_time": "10:30",
        "end_time": "12:00",
        "venue": "楽歩道前橋公園 芝生広場",
        "address": "前橋市大手町三丁目16番1号",
        "categories": ["キッズ", "外遊び", "読み聞かせ"],
        "description": "大型絵本の読み聞かせと大きなシャボン玉づくりの外遊びイベントです。レジャーシートをご持参ください。",
        "target_age": "乳幼児〜小学生と家族",
        "url": "https://www.igoo.info/events/maebashi-park-ohanashi/",
        "requires_reservation": False,
    },
    {
        "title": "元気21 こども音楽ミニコンサート＆楽器体験",
        "event_date": "2026-05-30",
        "start_time": "13:30",
        "end_time": "15:00",
        "venue": "前橋市中央公民館（前橋プラザ元気21）",
        "address": "前橋市本町二丁目12番1号",
        "categories": ["音楽", "ファミリー", "体験"],
        "description": "赤ちゃんが泣いても大丈夫！0歳から聴ける吹奏楽ミニコンサートと打楽器にさわってみようコーナー。要事前予約。",
        "target_age": "0歳〜小学生と保護者",
        "url": "https://www.igoo.info/events/genki21-kids-concert/",
        "requires_reservation": True,
    },
    # フィルタ除外確認用の大人向けダミーイベント
    {
        "title": "前橋まちなか地酒とクラフトビール飲み放題ナイト",
        "event_date": "2026-05-22",
        "start_time": "18:30",
        "end_time": "21:30",
        "venue": "前橋中央通り商店街 特設会場",
        "address": "前橋市千代田町",
        "categories": ["グルメ", "お酒", "20歳以上"],
        "description": "県内の酒蔵とブルワリーが集結する20歳以上限定の飲み放題イベント。",
        "target_age": "20歳以上",
        "url": "https://www.igoo.info/events/sake-beer-night/",
        "requires_reservation": True,
    },
    {
        "title": "経営者・個人事業主向け 異業種交流会＆不動産投資セミナー",
        "event_date": "2026-05-25",
        "start_time": "19:00",
        "end_time": "21:00",
        "venue": "前橋商工会議所",
        "address": "前橋市日吉町",
        "categories": ["ビジネスセミナー", "異業種交流会"],
        "description": "法人経営者および起業予定者向けの名刺交換会と資産運用セミナーです。",
        "target_age": "成人・経営者",
        "url": "https://www.igoo.info/events/business-seminar/",
        "requires_reservation": True,
    },
)


class IgooScraper:
    """
    まえばし igoo (https://www.igoo.info/) スクレイパー
    WordPress REST API JSON / HTML カレンダー / シードデータに対応し、
    `is_child_friendly_event` で子育て・親子向けイベントのみを抽出する。
    """

    def __init__(
        self,
        base_url: str = DEFAULT_IGOO_BASE_URL,
        wp_api_url: str = DEFAULT_IGOO_WP_API_URL,
        timeout: int = 10,
    ) -> None:
        self.base_url = base_url
        self.wp_api_url = wp_api_url
        self.timeout = timeout

    def _http_get(self, url: str) -> str:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "MaebashiKosodateBot/1.0 (+https://example.org)"},
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            charset = resp.headers.get_content_charset() or "utf-8"
            return resp.read().decode(charset, errors="replace")

    def parse_wp_json(
        self,
        payload: list[dict[str, Any]] | dict[str, Any] | str,
        default_year: Optional[int] = None,
        apply_filter: bool = True,
    ) -> list[RawEventRecord]:
        """
        WordPress REST API (`/wp-json/wp/v2/posts` または `/wp-json/tribe/events/v1/events`)
        のJSONレスポンスを解析し、`list[RawEventRecord]` に変換する。
        """
        if isinstance(payload, str):
            data = json.loads(payload)
        else:
            data = payload

        if isinstance(data, dict):
            items = data.get("events") or data.get("posts") or data.get("items") or [data]
        elif isinstance(data, list):
            items = data
        else:
            return []

        records: list[RawEventRecord] = []
        for item in items:
            if not isinstance(item, dict):
                continue

            # タイトル抽出 (WP標準の {"rendered": "..."} または文字列)
            raw_title_field = item.get("title", "")
            if isinstance(raw_title_field, dict):
                title = _strip_html_tags(str(raw_title_field.get("rendered", "")))
            else:
                title = _strip_html_tags(str(raw_title_field))
            if not title:
                continue

            # 本文・説明文抽出
            desc_field = (
                item.get("description")
                or item.get("content")
                or item.get("excerpt")
                or ""
            )
            if isinstance(desc_field, dict):
                description = _strip_html_tags(str(desc_field.get("rendered", "")))
            else:
                description = _strip_html_tags(str(desc_field))

            # カテゴリ抽出
            categories: list[str] = []
            raw_cats = item.get("categories") or item.get("tags") or []
            if isinstance(raw_cats, list):
                for c in raw_cats:
                    if isinstance(c, str):
                        categories.append(c)
                    elif isinstance(c, dict) and c.get("name"):
                        categories.append(str(c["name"]))
            # _embedded 内の wp:term からのカテゴリ抽出
            embedded = item.get("_embedded", {})
            if isinstance(embedded, dict):
                for term_group in embedded.get("wp:term", []):
                    if isinstance(term_group, list):
                        for term in term_group:
                            if isinstance(term, dict) and term.get("name"):
                                categories.append(str(term["name"]))

            if apply_filter and not is_child_friendly_event(title, description, categories):
                continue

            # 開催日の特定 (カスタムフィールド / start_date / 本文 / 投稿日)
            meta = item.get("meta") or item.get("acf") or {}
            if not isinstance(meta, dict):
                meta = {}

            date_candidates = [
                str(item.get("event_date", "")),
                str(item.get("start_date", "")),
                str(meta.get("event_date", "")),
                str(meta.get("start_date", "")),
                title,
                description,
                str(item.get("date", "")),
            ]
            ev_date: Optional[date] = None
            for cand in date_candidates:
                if cand:
                    ev_date = _extract_date_from_text(cand, default_year=default_year)
                    if ev_date:
                        break
            if ev_date is None:
                continue

            # 開始・終了時刻の特定
            start_time = (
                item.get("start_time")
                or meta.get("start_time")
                or None
            )
            end_time = (
                item.get("end_time")
                or meta.get("end_time")
                or None
            )
            if not start_time:
                st_date_str = str(item.get("start_date", ""))
                m_st = re.search(r"(\d{2}:\d{2})", st_date_str)
                if m_st:
                    start_time = m_st.group(1)
                ed_date_str = str(item.get("end_date", ""))
                m_ed = re.search(r"(\d{2}:\d{2})", ed_date_str)
                if m_ed:
                    end_time = m_ed.group(1)
            if not start_time:
                start_time, end_time = extract_time_range(f"{title} {description}")

            # 会場・住所の特定
            venue_field = item.get("venue") or meta.get("venue") or meta.get("place")
            venue_name = ""
            address: Optional[str] = item.get("address") or meta.get("address")
            if isinstance(venue_field, dict):
                venue_name = str(venue_field.get("venue") or venue_field.get("name") or "")
                address = address or venue_field.get("address")
            elif isinstance(venue_field, str):
                venue_name = venue_field
            if not venue_name:
                venue_name = _extract_venue_from_text(description)

            facility = resolve_facility(venue_name) or resolve_facility(title)
            if facility and not address and facility.address:
                address = facility.address

            source_url = str(item.get("link") or item.get("url") or self.base_url)
            target_age = str(
                item.get("target_age")
                or meta.get("target_age")
                or _extract_target_age_from_text(description)
            )

            req_res = item.get("requires_reservation")
            if req_res is None:
                if any(w in description for w in ("要予約", "要事前予約", "事前申込制")):
                    req_res = True
                elif any(w in description for w in ("予約不要", "申込不要", "当日直接")):
                    req_res = False

            records.append(
                RawEventRecord(
                    source_type=SourceType.IGOO,
                    source_url=source_url,
                    raw_title=title,
                    event_date=ev_date,
                    raw_venue_name=venue_name,
                    raw_start_time=start_time,
                    raw_end_time=end_time,
                    raw_description=description,
                    raw_target_age=target_age,
                    raw_categories=categories or ["まちなかイベント"],
                    requires_reservation=req_res,
                    address=address,
                    is_cancelled="中止" in title or "中止" in description,
                    facility_hint_id=facility.id if facility else None,
                )
            )

        return records

    def parse_html(
        self,
        html: str,
        default_year: Optional[int] = None,
        apply_filter: bool = True,
    ) -> list[RawEventRecord]:
        """
        igoo のHTMLカレンダーまたはイベント一覧ページを解析し `list[RawEventRecord]` を返す。
        """
        year = default_year or date.today().year
        parser = _IgooHtmlCalendarParser()
        parser.feed(html)

        records: list[RawEventRecord] = []
        for block in parser.items:
            text = block["text"]
            title = block["title"] or text.split(" ")[0]
            categories = block["categories"]
            data_attrs = block["data_attrs"]

            if apply_filter and not is_child_friendly_event(title, text, categories):
                continue

            ev_date = (
                _extract_date_from_text(data_attrs.get("datetime", ""), default_year=year)
                or _extract_date_from_text(data_attrs.get("data-date", ""), default_year=year)
                or _extract_date_from_text(text, default_year=year)
            )
            if ev_date is None:
                continue

            start_time, end_time = extract_time_range(text)
            venue_name = data_attrs.get("data-venue") or _extract_venue_from_text(text)
            facility = resolve_facility(venue_name) or resolve_facility(title)

            raw_link = block["links"][0] if block["links"] else self.base_url
            source_url = urllib.parse.urljoin(self.base_url, raw_link)

            req_res: Optional[bool] = None
            if any(w in text for w in ("要予約", "要事前予約", "事前申込")):
                req_res = True
            elif any(w in text for w in ("予約不要", "申込不要")):
                req_res = False

            records.append(
                RawEventRecord(
                    source_type=SourceType.IGOO,
                    source_url=source_url,
                    raw_title=title,
                    event_date=ev_date,
                    raw_venue_name=venue_name,
                    raw_start_time=start_time,
                    raw_end_time=end_time,
                    raw_description=text,
                    raw_target_age=_extract_target_age_from_text(text),
                    raw_categories=categories or ["まちなかイベント"],
                    requires_reservation=req_res,
                    address=facility.address if facility and facility.address else None,
                    is_cancelled="中止" in title or "中止" in text,
                    facility_hint_id=facility.id if facility else None,
                )
            )

        return records

    def get_seed_records(
        self,
        year: Optional[int] = None,
        month: Optional[int] = None,
        apply_filter: bool = True,
    ) -> list[RawEventRecord]:
        """シードデータから igoo の `RawEventRecord` リストを取得する"""
        records = self.parse_wp_json(
            list(IGOO_EVENT_SEEDS),
            default_year=year,
            apply_filter=apply_filter,
        )
        if year is not None and month is not None:
            # シードデータの年月が指定年月と異なる場合は指定年月に合わせて調整可能にする
            adjusted: list[RawEventRecord] = []
            for r in records:
                day = min(r.event_date.day, 28)
                r.event_date = date(year, month, day)
                adjusted.append(r)
            return adjusted
        return records

    def fetch_events(
        self,
        year: Optional[int] = None,
        month: Optional[int] = None,
        json_data: Optional[list[dict[str, Any]] | dict[str, Any] | str] = None,
        html: Optional[str] = None,
        use_seed_fallback: bool = True,
        apply_filter: bool = True,
        use_live: bool = False,
    ) -> list[RawEventRecord]:
        """
        igoo からイベントを取得し、子育て向けフィルタを適用した `list[RawEventRecord]` を返す。
        """
        if json_data is not None:
            return self.parse_wp_json(json_data, default_year=year, apply_filter=apply_filter)

        if html is not None:
            return self.parse_html(html, default_year=year, apply_filter=apply_filter)

        if use_live:
            # 1. WordPress REST API を試行
            try:
                raw_json = self._http_get(self.wp_api_url)
                records = self.parse_wp_json(raw_json, default_year=year, apply_filter=apply_filter)
                if records:
                    return records
            except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
                pass

            # 2. トップ/イベントHTMLをフォールバック試行
            try:
                raw_html = self._http_get(self.base_url)
                records = self.parse_html(raw_html, default_year=year, apply_filter=apply_filter)
                if records:
                    return records
            except (urllib.error.URLError, TimeoutError, OSError):
                pass

        if use_seed_fallback:
            return self.get_seed_records(year=year, month=month, apply_filter=apply_filter)
        return []
