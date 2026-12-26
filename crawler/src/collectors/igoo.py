"""
まえばし igoo（FullCalendar AJAX JSON ＆ 個別イベント詳細 HTML）コレクター
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from html import unescape
from html.parser import HTMLParser
import json
import re
import time
from typing import Optional
import unicodedata
import urllib.parse

from ..facilities import resolve_facility
from ..models import RawEventRecord, SourceType
from ..normalizers.schedule_parser import extract_time_range
from .common import (
    NON_EVENT_TITLES,
    _build_related_links,
    _expand_date_span,
    _extract_iso_time,
    _http_get_text,
    _infer_igoo_reservation,
    _parse_iso_date,
    _scrub_pii,
    _strip_html,
    _truncate_text,
    extract_instagram_urls_from_html,
)

IGOO_FULLCAL_BASE_URL = "https://www.igoo.info/wp/wp-admin/admin-ajax.php"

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
    "はしご酒",
    "飲み歩き",
    "ちょい飲み",
    "忘年会",
    "大忘年会",
    "夜イベント",
    "夜のまちなか",
    "語る夜",
    # 出会い・年齢制限・大人対象関連
    "婚活",
    "街コン",
    "合コン",
    "相席",
    "恋活",
    "20歳以上",
    "18歳以上",
    "成人限定",
    "大人限定",
    "大人向け",
    "大人の女性",
    "大人の男性",
    "未成年不可",
    "お子様連れ不可",
    # ビジネス・投資・金融・専門セミナー関連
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
    "nisa",
    "ideco",
    "金融市場",
    "経済・市場",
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
    "演奏会",
    "吹奏楽",
    "オーケストラ",
    "もちつき",
    "餅つき",
    "キッチンカー",
    "スタンプラリー",
    "公園",
    # ※「イベント広場」などの会場名や「入場無料」だけでは大人向け展示・講座も通過するため許可ワードに含めない
    "全年齢",
    "どなたでも",
)


def is_excluded_adult_event(
    title: str,
    description: str,
    categories: list[str],
) -> bool:
    """大人向け除外キーワード（飲酒・ナイトライフ・婚活・投資/金融セミナー等）に該当するかを判定する"""
    combined_raw = " ".join([title or "", description or "", " ".join(categories or [])])
    norm = unicodedata.normalize("NFKC", combined_raw).lower()
    if not norm.strip():
        return False
    return any(ng_word.lower() in norm for ng_word in ADULT_EXCLUSION_KEYWORDS)


def is_child_friendly_event(
    title: str,
    description: str,
    categories: list[str],
) -> bool:
    """
    igoo のイベント情報（タイトル・説明文・カテゴリ一覧）を検査し、
    子育て世代・親子向けイベント（または全年齢対象のマルシェ・文化イベント等）であれば True、
    大人向けの飲酒イベント・婚活・ビジネス/金融セミナー等であれば False を返す。
    """
    combined_raw = " ".join([title or "", description or "", " ".join(categories or [])])
    norm = unicodedata.normalize("NFKC", combined_raw).lower()

    if not norm.strip():
        return False

    # 1. 大人向け除外キーワードが含まれている場合は即座に除外
    if is_excluded_adult_event(title, description, categories):
        return False

    # 2. 子ども・親子・子育て直接キーワード（または「5歳以下無料」等の子ども年齢料金表記）があれば通過
    for ok_word in CHILD_DIRECT_KEYWORDS:
        if ok_word.lower() in norm:
            return True
    if re.search(r"(?:[0-9]|1[0-2])\s*(?:歳|才)(?:以下|未満)", norm):
        return True

    # 3. 全年齢対象のマルシェ・文化イベント・ワークショップ等が含まれていれば通過
    for cultural_word in ALL_AGES_CULTURAL_KEYWORDS:
        if cultural_word.lower() in norm:
            return True

    return False



@dataclass
class IgooEventDetail:
    """まえばし igoo の個別イベント詳細ページ (`<table class="evst">`) から抽出した詳細情報"""
    time_text: str = ""
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    venue_text: str = ""
    fee_text: str = ""
    registration_text: str = ""
    requires_reservation: Optional[bool] = None
    target_age_text: str = ""
    content_text: str = ""
    organizer_text: str = ""
    official_url: Optional[str] = None
    instagram_urls: list[str] = field(default_factory=list)


class _IgooDetailTableParser(HTMLParser):
    """igoo 個別イベントページの `<table class="evst">` から `<th>` / `<td>` ペアを抽出するパーサー"""

    def __init__(self) -> None:
        super().__init__()
        self._table_depth = 0
        self._in_evst = False
        self._in_tr = False
        self._current_cell: Optional[str] = None  # "th" | "td"
        self._th_parts: list[str] = []
        self._td_parts: list[str] = []
        self._td_links: list[str] = []
        self.rows: list[tuple[str, str, list[str]]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        attr_map = dict(attrs)
        if tag == "table":
            classes = (attr_map.get("class") or "").split()
            if "evst" in classes and not self._in_evst:
                self._in_evst = True
                self._table_depth = 1
            elif self._in_evst:
                self._table_depth += 1
            return

        if not self._in_evst:
            return

        if tag == "tr":
            self._in_tr = True
            self._th_parts = []
            self._td_parts = []
            self._td_links = []
        elif tag in ("th", "td") and self._in_tr:
            self._current_cell = tag
        elif tag == "br" and self._current_cell == "td":
            self._td_parts.append("\n")
        elif tag == "a" and self._current_cell == "td":
            href = (attr_map.get("href") or "").strip()
            if href.startswith(("http://", "https://")):
                self._td_links.append(href)

    def handle_endtag(self, tag: str) -> None:
        if tag == "table" and self._in_evst:
            self._table_depth -= 1
            if self._table_depth <= 0:
                self._in_evst = False
                self._table_depth = 0
            return

        if not self._in_evst:
            return

        if tag in ("p", "div", "li") and self._current_cell == "td":
            self._td_parts.append("\n")
        elif tag == self._current_cell:
            self._current_cell = None
        elif tag == "tr" and self._in_tr:
            raw_th = unescape("".join(self._th_parts))
            norm_th = re.sub(r"[\s　]+", "", unicodedata.normalize("NFKC", raw_th))
            raw_td = unescape("".join(self._td_parts))
            td_lines = [" ".join(line.split()) for line in raw_td.splitlines()]
            clean_td = "\n".join(line for line in td_lines if line).strip()
            if norm_th:
                self.rows.append((norm_th, clean_td, list(self._td_links)))
            self._in_tr = False

    def handle_data(self, data: str) -> None:
        if not self._in_evst or not self._current_cell:
            return
        if self._current_cell == "th":
            self._th_parts.append(data)
        elif self._current_cell == "td":
            self._td_parts.append(data)


def _is_multi_slot_time_text(time_text: str, start_time: Optional[str], end_time: Optional[str]) -> bool:
    """単純な『12:00〜17:00』以外に複数の時間帯や補足注記が含まれているかを判定する"""
    if not time_text:
        return False
    if "\n" in time_text:
        return True
    norm = unicodedata.normalize("NFKC", time_text).strip()
    # 単一範囲（例: 12:00~17:00, 10時から16時）のみなら日時欄と重複するため不要
    if start_time and re.fullmatch(
        r"(?:午前|午後)?\s*\d{1,2}(?::\d{2}|時(?:\d{1,2}分|半)?)\s*(?:[~～〜\-－ー]|から)\s*(?:(?:午前|午後)?\s*\d{1,2}(?::\d{2}|時(?:\d{1,2}分|半)?))?(?:頃|ころ|予定|まで)?",
        norm,
    ):
        return False
    return len(norm) >= 12


def parse_igoo_event_detail_html(html: str) -> IgooEventDetail:
    """まえばし igoo の個別イベント詳細ページ HTML から時間・内容・料金・申込方法等を抽出する"""
    parser = _IgooDetailTableParser()
    parser.feed(html)

    detail = IgooEventDetail()
    ig_candidates: list[str] = []
    for label, value, links in parser.rows:
        if not value and not links:
            continue
        # イベント詳細表内の Instagram リンクを収集（ヘッダ/フッタの igoo_maebashi は自然に除外される）
        for href in links:
            if "instagram.com" in href.lower():
                ig_candidates.append(href)
        for ig_u in extract_instagram_urls_from_html(value):
            ig_candidates.append(ig_u)
        # 「お問合せ先」は個人のメールアドレスや電話番号が含まれるため意図的に除外する
        if any(k in label for k in ("問合せ", "問い合わせ", "連絡先")):
            continue
        if label in ("時間", "開催時間"):
            detail.time_text = value
            st, et = extract_time_range(value)
            detail.start_time = st
            detail.end_time = et
        elif label in ("会場", "場所") and not detail.venue_text:
            detail.venue_text = value
        elif label in ("料金", "参加費", "入場料"):
            detail.fee_text = _scrub_pii(value)
        elif any(k in label for k in ("申込", "受付方法", "予約")):
            detail.registration_text = _scrub_pii(value)
            detail.requires_reservation = _infer_igoo_reservation(detail.registration_text)
        elif label in ("対象", "対象年齢", "対象者"):
            detail.target_age_text = value
        elif label in ("内容", "イベント内容", "概要"):
            detail.content_text = _scrub_pii(value)
        elif label == "主催":
            detail.organizer_text = value
        elif label in ("URL", "公式URL", "ホームページ", "HP"):
            for href in links:
                if "igoo.info" not in href:
                    detail.official_url = href
                    break

    # igoo 詳細ページでは `<table class="evst">` 外の `<a class="sharebutton">` 等に
    # 主催者 Instagram が掲載されるため、ページ全体から抽出（ポータル公式 `igoo_maebashi` は除外済み）
    ig_candidates.extend(extract_instagram_urls_from_html(html))
    detail.instagram_urls = _build_related_links(primary_url="", extracted_instagram_urls=ig_candidates)
    return detail


def _build_igoo_summary(
    detail: Optional[IgooEventDetail],
    categories: list[str],
    raw_venue: str,
) -> str:
    """igoo 詳細ページから抽出した内容・料金・申込方法をもとに、読みやすい概要文を組み立てる"""
    if detail and (detail.content_text or detail.fee_text or detail.registration_text):
        parts: list[str] = []
        if detail.content_text:
            parts.append(_truncate_text(detail.content_text, max_chars=800))
        meta_lines: list[str] = []
        if detail.time_text and _is_multi_slot_time_text(
            detail.time_text, detail.start_time, detail.end_time
        ):
            compact_time = " / ".join(line.strip() for line in detail.time_text.splitlines() if line.strip())
            meta_lines.append(f"時間: {_truncate_text(compact_time, max_chars=200)}")
        if detail.fee_text:
            compact_fee = " ".join(detail.fee_text.split())
            meta_lines.append(f"料金: {_truncate_text(compact_fee, max_chars=250)}")
        if detail.registration_text:
            compact_reg = " ".join(detail.registration_text.split())
            meta_lines.append(f"申込・受付: {_truncate_text(compact_reg, max_chars=300)}")
        if meta_lines:
            parts.append("\n".join(meta_lines))
        return "\n\n".join(parts)

    summary_parts = []
    if categories:
        summary_parts.append(f"カテゴリ: {'・'.join(categories)}")
    if raw_venue:
        summary_parts.append(f"会場: {raw_venue}")
    summary_parts.append("詳細はまえばし igoo のイベントページをご確認ください。")
    return " / ".join(summary_parts)


def collect_igoo_fullcal_json(
    window_start: date,
    window_end: date,
    fetch_details: bool = True,
    detail_delay_seconds: float = 0.2,
) -> list[RawEventRecord]:
    """3. まえばし igoo の Event Organiser FullCalendar AJAX JSON + 詳細ページから子育て・親子向けイベントを収集"""
    # FullCalendar の end は排他的 ([start, end)) のため、window_end 当日のイベントを取りこぼさないよう +1 日して問い合わせる
    query = urllib.parse.urlencode(
        {
            "action": "eventorganiser-fullcal",
            "start": window_start.isoformat(),
            "end": (window_end + timedelta(days=1)).isoformat(),
        }
    )
    url = f"{IGOO_FULLCAL_BASE_URL}?{query}"
    raw_text = _http_get_text(url)
    items = json.loads(raw_text)
    if not isinstance(items, list):
        return []

    detail_cache: dict[str, Optional[IgooEventDetail]] = {}
    records: list[RawEventRecord] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        title = unescape(str(item.get("title") or "")).strip()
        event_url = str(item.get("url") or "").strip()
        start_raw = str(item.get("start") or "").strip()
        end_raw = str(item.get("end") or "").strip()
        desc_html = str(item.get("description") or "")

        if not title or not event_url or not start_raw:
            continue
        if any(k in title for k in NON_EVENT_TITLES):
            continue

        # `<div class="cat-text"><p>聴く</p>...</div>` から igoo 標準カテゴリを抽出
        categories = [
            unescape(c).strip()
            for c in re.findall(r"<p>([^<]+)</p>", desc_html)
            if c.strip()
        ]
        # `<div class="venue-text">会場名</div>` から会場を抽出
        m_venue = re.search(r'class=["\']venue-text["\'][^>]*>(.*?)</div>', desc_html, re.S)
        raw_venue = _strip_html(m_venue.group(1)) if m_venue else ""
        raw_venue = re.sub(r"^(会場|集合場所|場所)\s*[：:]\s*", "", raw_venue).strip()
        if not raw_venue:
            raw_venue = "前橋まちなか"

        plain_desc = _strip_html(desc_html)

        # 第1段階（詳細取得前）: タイトル・簡易説明だけで明確に大人向け（忘年会・婚活・投資等）と分かるものを除外
        if is_excluded_adult_event(title=title, description=plain_desc, categories=categories):
            continue

        start_date = _parse_iso_date(start_raw)
        end_date = _parse_iso_date(end_raw) if end_raw else start_date
        if not start_date:
            continue
        if end_date is None:
            end_date = start_date

        all_day = bool(item.get("allDay", False))
        # FullCalendar の終日イベントは end が翌日 00:00 になる仕様を補正
        if all_day and end_date > start_date and "T00:00:00" in end_raw:
            end_date = end_date - timedelta(days=1)

        expanded_dates = _expand_date_span(start_date, end_date, window_start, window_end)
        if not expanded_dates:
            continue

        # 詳細取得を無効化している場合のみタイトルベースで判定
        if not fetch_details:
            if not is_child_friendly_event(title=title, description=plain_desc, categories=categories):
                continue

        # 個別イベント詳細ページから時間・内容・料金・申込方法を取得（同一URLはキャッシュ）
        detail: Optional[IgooEventDetail] = None
        if fetch_details:
            if event_url not in detail_cache:
                if detail_cache and detail_delay_seconds > 0:
                    time.sleep(detail_delay_seconds)
                try:
                    detail_html = _http_get_text(event_url)
                    detail_cache[event_url] = parse_igoo_event_detail_html(detail_html)
                except Exception:
                    detail_cache[event_url] = None
            detail = detail_cache[event_url]

            # 第2段階（本判定）: タイトル＋詳細本文＋対象年齢＋料金欄を含めて子ども・ファミリー向けかを判定
            detail_blob = " ".join(
                part
                for part in (
                    plain_desc,
                    detail.content_text if detail else "",
                    detail.target_age_text if detail else "",
                    detail.fee_text if detail else "",
                )
                if part
            )
            if not is_child_friendly_event(
                title=title,
                description=detail_blob,
                categories=categories,
            ):
                continue

        cal_start_time = None if all_day else _extract_iso_time(start_raw)
        cal_end_time = None if all_day else _extract_iso_time(end_raw)
        start_time = (detail.start_time if detail and detail.start_time else None) or cal_start_time
        end_time = (detail.end_time if detail and detail.end_time else None) or cal_end_time

        venue_candidate = " ".join(raw_venue.split())
        if (not venue_candidate or venue_candidate == "前橋まちなか") and detail and detail.venue_text:
            venue_candidate = " ".join(detail.venue_text.splitlines()[0].split())

        facility = resolve_facility(venue_candidate)
        venue_name = facility.official_name if facility else venue_candidate
        address = facility.address if (facility and facility.address) else None

        summary = _build_igoo_summary(detail, categories, venue_candidate)
        requires_reservation = detail.requires_reservation if detail else None
        raw_target_age = detail.target_age_text if detail and detail.target_age_text else ""

        sub_links = _build_related_links(
            primary_url=event_url,
            extracted_instagram_urls=detail.instagram_urls if detail else None,
            facility=facility,
        )

        for ev_date in expanded_dates:
            records.append(
                RawEventRecord(
                    source_type=SourceType.IGOO,
                    source_url=event_url,
                    raw_title=title,
                    event_date=ev_date,
                    raw_venue_name=venue_name,
                    raw_start_time=start_time,
                    raw_end_time=end_time,
                    raw_description=summary,
                    raw_target_age=raw_target_age,
                    raw_categories=categories,
                    requires_reservation=requires_reservation,
                    address=address,
                    facility_hint_id=facility.id if facility else None,
                    sub_source_urls=list(sub_links),
                )
            )

    return records
