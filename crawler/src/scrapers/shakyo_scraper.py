"""
前橋市社会福祉協議会（社協）子育てサロン スクレイパー＆定期開催ルール展開モジュール

社協の子育てサロン一覧ページ（HTMLテーブルまたは定義済みサロン一覧）から、
「毎月第3水曜日 10:00～11:30」「第2・第4土曜日 9:30〜11:00」「最終金曜日 10:00〜11:30」
「偶数月第2木曜日 10:00〜11:00」等の日本語定期開催ルールを解析し、
指定年月の具体的な開催日 (`RawEventRecord`) リストへ展開する。
"""
from __future__ import annotations

import calendar
from datetime import date
from html.parser import HTMLParser
import re
from typing import Optional
import unicodedata
import urllib.error
import urllib.request

from ..facilities import resolve_facility
from ..models import RawEventRecord, SourceType

WEEKDAY_MAP: dict[str, int] = {
    "月": 0,
    "火": 1,
    "水": 2,
    "木": 3,
    "金": 4,
    "土": 5,
    "日": 6,
}

DEFAULT_SHAKYO_URL = "https://www.mae-shakyo.or.jp/kodomo/folder108/kosodate_salon.html"


def _normalize_rule_text(text: str) -> str:
    """全角英数字・記号をNFKC正規化し、正午表記や波ダッシュ・ハイフン類を統一する"""
    norm = unicodedata.normalize("NFKC", text)
    # 「正午」を時刻レンジ抽出できるよう「12時00分」へ正規化
    norm = norm.replace("正午", "12時00分")
    # 各種波ダッシュ・長音・チルダ・ハイフンを「〜」に統一（時刻範囲抽出用）
    norm = re.sub(r"[~～〜〰﹣－—–−]", "〜", norm)
    return norm.strip()


def _parse_single_time(
    ampm: Optional[str],
    hour_str: str,
    minute_str: Optional[str],
    default_pm: bool = False,
) -> Optional[str]:
    """時・分文字列と午前/午後指定から 'HH:MM' 形式の文字列を生成する"""
    try:
        hour = int(hour_str)
        minute = int(minute_str) if minute_str is not None else 0
    except ValueError:
        return None

    if ampm == "午後" or (ampm is None and default_pm and 1 <= hour <= 11):
        if hour < 12:
            hour += 12
    elif ampm == "午前" and hour == 12:
        hour = 0

    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return f"{hour:02d}:{minute:02d}"


def extract_time_range(rule_text: str) -> tuple[Optional[str], Optional[str]]:
    """
    ルール文字列から開始時刻・終了時刻 ('HH:MM', 'HH:MM') を抽出する。
    対応例:
    - '10:00～11:30' / '9:30〜11:00'
    - '午前10時〜11時30分' / '午前9時30分〜午前11時'
    - '午後1時30分〜3時' / '13時30分〜15時00分'
    """
    norm = _normalize_rule_text(rule_text)

    # パターン1: コロン区切り (例: 午前10:00〜11:30, 9:30〜11:00)
    colon_pattern = re.compile(
        r"(午前|午後)?\s*(\d{1,2})\s*:\s*(\d{2})\s*(?:〜|から|-)\s*(午前|午後)?\s*(\d{1,2})\s*:\s*(\d{2})"
    )
    m = colon_pattern.search(norm)
    if m:
        ampm1, h1, m1, ampm2, h2, m2 = m.groups()
        start = _parse_single_time(ampm1, h1, m1)
        # 開始が午後、または開始時刻より終了時刻の数値が小さい場合(例: 13:00〜3:00, 10:00〜1:00)は午後補完
        infer_pm = (ampm1 == "午後") or (
            ampm2 is None and int(h2) < int(h1) and 1 <= int(h2) <= 7
        )
        end = _parse_single_time(ampm2, h2, m2, default_pm=infer_pm)
        return start, end

    # パターン2: 「時」「分」表記 (例: 午前10時〜11時30分, 午後1時30分〜3時, 10時から16時)
    # 「2時間30分」のような所要時間を時刻として誤認しないよう (?!間) を付ける
    jp_time_pattern = re.compile(
        r"(午前|午後)?\s*(\d{1,2})\s*時(?!間)\s*(?:(\d{1,2})\s*分|(半))?\s*(?:〜|から|-)\s*(午前|午後)?\s*(\d{1,2})\s*時(?!間)\s*(?:(\d{1,2})\s*分|(半))?"
    )
    m = jp_time_pattern.search(norm)
    if m:
        ampm1, h1, m1, half1, ampm2, h2, m2, half2 = m.groups()
        # 「10時半」のような表記対応
        if m1 is None and half1 == "半":
            m1 = "30"
        if m2 is None and half2 == "半":
            m2 = "30"
        start = _parse_single_time(ampm1, h1, m1)
        infer_pm = (ampm1 == "午後") or (
            ampm2 is None and int(h2) < int(h1) and 1 <= int(h2) <= 7
        )
        end = _parse_single_time(ampm2, h2, m2, default_pm=infer_pm)
        return start, end

    # パターン3: 単一時刻のみ記載されている場合 (例: 10:00〜)
    single_colon = re.search(r"(午前|午後)?\s*(\d{1,2})\s*:\s*(\d{2})", norm)
    if single_colon:
        ampm1, h1, m1 = single_colon.groups()
        return _parse_single_time(ampm1, h1, m1), None

    # パターン4: 単一の「時」「分」表記 (例: 10時〜, 午前10時30分〜 / 「2時間」等の所要時間は除外)
    single_jp = re.search(r"(午前|午後)?\s*(\d{1,2})\s*時(?!間)\s*(?:(\d{1,2})\s*分|(半))?", norm)
    if single_jp:
        ampm1, h1, m1, half1 = single_jp.groups()
        if m1 is None and half1 == "半":
            m1 = "30"
        return _parse_single_time(ampm1, h1, m1), None

    return None, None


def _get_weekday_dates_in_month(year: int, month: int, weekday: int) -> list[date]:
    """指定年月の特定曜日 (0=月..6=日) の日付リストを昇順で返す"""
    _, last_day = calendar.monthrange(year, month)
    result: list[date] = []
    for day in range(1, last_day + 1):
        d = date(year, month, day)
        if d.weekday() == weekday:
            result.append(d)
    return result


def expand_schedule_rule(
    rule_text: str,
    year: int,
    month: int,
) -> list[tuple[date, Optional[str], Optional[str]]]:
    """
    日本語の定期開催ルール文字列を受け取り、指定された `(year, month)` における
    具体的な開催日リスト `[(date, start_time, end_time), ...]` に展開する。

    対応ルール例:
    - '毎月第3水曜日 10:00～11:30'
    - '第2・第4土曜日 9:30〜11:00'
    - '第1・3火曜日 午前10時〜11時30分'
    - '最終金曜日 10:00〜11:30'
    - '偶数月第2木曜日 10:00〜11:00'
    - '奇数月第1水曜日 10:00〜11:30'
    - '毎週水曜日 10:00〜11:30'
    - '毎月15日 10:00〜11:00'
    """
    if not rule_text or not (1 <= month <= 12):
        return []

    norm = _normalize_rule_text(rule_text)

    # 休止月チェック (例: "8月を除く", "8月は休み", "8月休止")
    excluded_months = re.findall(r"(\d{1,2})月\s*(?:を?\s*除く|は?\s*お?休み|休止)", norm)
    for ex_m in excluded_months:
        if int(ex_m) == month:
            return []

    # 偶数月・奇数月チェック
    if "偶数月" in norm and "奇数月" not in norm:
        if month % 2 != 0:
            return []
    if "奇数月" in norm and "偶数月" not in norm:
        if month % 2 == 0:
            return []

    # 特定月限定チェック (例: "5月・10月 第2水曜日" など、「毎月」がなく特定月が指定されている場合)
    # ※「第4月曜日」「第2、3月曜日」の「4月」「3月」を特定月と誤認しないよう `(?!曜)` を付ける
    explicit_months = [
        int(m_str)
        for m_str in re.findall(r"(?<!第)(\d{1,2})月(?!曜|\s*(?:を?\s*除く|は?\s*お?休み|休止))", norm)
    ]
    if explicit_months and "毎月" not in norm and month not in explicit_months:
        return []

    start_time, end_time = extract_time_range(norm)
    matched_dates: set[date] = set()

    # 1. 「第N・第M・最終 <曜>曜日」パターン
    # 例: "第2・第4土曜日", "第1・3火曜日", "第2、第4水曜", "毎月第3水曜日", "第2・最終金曜日"
    nth_weekday_pattern = re.compile(
        r"((?:(?:第\s*[1-5]|最終|[1-5])\s*(?:[・、,，/／及びと]\s*)?)+)\s*([月火水木金土日])(?:曜|曜日)"
    )
    for match in nth_weekday_pattern.finditer(norm):
        spec_part, wd_char = match.groups()
        # spec_part に「第」も「最終」も含まれない単なる数字（時刻の一部等）は除外
        if "第" not in spec_part and "最終" not in spec_part:
            continue
        weekday = WEEKDAY_MAP[wd_char]
        wd_dates = _get_weekday_dates_in_month(year, month, weekday)

        # 第N の数値リストを抽出
        ordinals = [int(n) for n in re.findall(r"[1-5]", spec_part)]
        for n in ordinals:
            if 1 <= n <= len(wd_dates):
                matched_dates.add(wd_dates[n - 1])

        if "最終" in spec_part and wd_dates:
            matched_dates.add(wd_dates[-1])

    # 2. 単独の「最終<曜>曜日」パターン (上記正規表現でもマッチするが念のため明示対応)
    for match in re.finditer(r"最終\s*([月火水木金土日])(?:曜|曜日)", norm):
        wd_char = match.group(1)
        wd_dates = _get_weekday_dates_in_month(year, month, WEEKDAY_MAP[wd_char])
        if wd_dates:
            matched_dates.add(wd_dates[-1])

    # 3. 「毎週 <曜>（・<曜>）曜日」パターン
    for match in re.finditer(
        r"毎週\s*([月火水木金土日](?:\s*[・、,，]\s*[月火水木金土日])*)\s*(?:曜|曜日)", norm
    ):
        wd_group = match.group(1)
        for wd_char in re.findall(r"[月火水木金土日]", wd_group):
            for d in _get_weekday_dates_in_month(year, month, WEEKDAY_MAP[wd_char]):
                matched_dates.add(d)

    # 3b. 「火曜日 10:00-11:30」のように「毎週」「第N」「最終」を省略した単独曜日パターン
    if not matched_dates and "第" not in norm and "最終" not in norm:
        bare_wd = re.match(r"^\s*([月火水木金土日])(?:曜日|曜)(?:\s|$)", norm)
        if bare_wd:
            for d in _get_weekday_dates_in_month(year, month, WEEKDAY_MAP[bare_wd.group(1)]):
                matched_dates.add(d)

    # 4. 「毎月N日」または「M月D日」の固定日パターン
    _, last_day = calendar.monthrange(year, month)
    for match in re.finditer(r"(?:毎月|(?:\d{1,2})月)\s*(\d{1,2})\s*日", norm):
        day_num = int(match.group(1))
        if 1 <= day_num <= last_day:
            matched_dates.add(date(year, month, day_num))

    return [(d, start_time, end_time) for d in sorted(matched_dates)]


# 前橋市社会福祉協議会の実在地区子育てサロンデータに基づくシード定義
SHAKYO_SALON_SEEDS: tuple[dict[str, str], ...] = (
    {
        "salon_name": "子育てサロン「さくらんぼ」",
        "area": "本町・中央地区",
        "venue_name": "前橋市総合福祉会館 2階 児童室",
        "facility_hint_id": "sogo_fukushi_kaikan",
        "address": "前橋市日吉町二丁目17番地10",
        "rule_text": "毎月第3水曜日 10:00～11:30",
        "target_age": "0歳〜未就学児と保護者",
        "description": "地域の主任児童委員・民生委員と一緒に、親子で自由遊びや手遊び・絵本の読み聞かせを楽しむ子育てサロンです。",
        "requires_reservation": "不要",
    },
    {
        "salon_name": "子育てサロン「ぽかぽか」",
        "area": "東地区",
        "venue_name": "第三コミュニティセンター 和室",
        "facility_hint_id": "daisan_community",
        "address": "前橋市小相木町",
        "rule_text": "第2・第4土曜日 9:30〜11:00",
        "target_age": "未就園児と保護者",
        "description": "季節の工作やリトミック、保護者同士のおしゃべり交流会を行っています。",
        "requires_reservation": "不要",
    },
    {
        "salon_name": "桂萱子育てサロン「すくすく」",
        "area": "桂萱地区",
        "venue_name": "桂萱公民館 ホール",
        "facility_hint_id": "kaigaya_kominkan",
        "address": "前橋市上泉町",
        "rule_text": "毎月最終金曜日 10:00〜11:30",
        "target_age": "0歳〜就学前のお子さんと保護者、妊婦さん",
        "description": "広いホールでのびのび身体を動かして遊べます。身体測定や育児相談も実施しています。",
        "requires_reservation": "不要",
    },
    {
        "salon_name": "元総社子育てサロン「にこにこ」",
        "area": "元総社地区",
        "venue_name": "元総社市民サービスセンター",
        "facility_hint_id": "motosoja_service_center",
        "address": "前橋市元総社町",
        "rule_text": "偶数月第2木曜日 10:00〜11:00",
        "target_age": "乳幼児（0歳〜3歳中心）と保護者",
        "description": "ふれあい遊び、パネルシアター、絵本の読み聞かせなど親子でほっと一息つけるサロンです。",
        "requires_reservation": "不要",
    },
    {
        "salon_name": "大胡子育てサロン「ひまわり」",
        "area": "大胡地区",
        "venue_name": "大胡福祉サービスセンターいこいの家",
        "facility_hint_id": "oogo_ikoi",
        "address": "前橋市大胡町",
        "rule_text": "毎月第1・第3火曜日 午前10時〜11時30分",
        "target_age": "未就学児と保護者",
        "description": "おもちゃ遊びや季節の行事、誕生会、子育て情報交換を行う地域サロンです。",
        "requires_reservation": "不要",
    },
)


class _ShakyoTableParser(HTMLParser):
    """社協子育てサロンページのHTMLテーブル (`<table>`) から行データを抽出するパーサー"""

    def __init__(self) -> None:
        super().__init__()
        self.in_tr = False
        self.in_cell = False
        self.current_cell_parts: list[str] = []
        self.current_row: list[str] = []
        self.rows: list[list[str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        if tag == "tr":
            self.in_tr = True
            self.current_row = []
        elif tag in ("td", "th") and self.in_tr:
            self.in_cell = True
            self.current_cell_parts = []
        elif tag == "br" and self.in_cell:
            self.current_cell_parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th") and self.in_cell:
            cell_text = " ".join("".join(self.current_cell_parts).split())
            self.current_row.append(cell_text)
            self.in_cell = False
        elif tag == "tr" and self.in_tr:
            if any(self.current_row):
                self.rows.append(self.current_row)
            self.in_tr = False

    def handle_data(self, data: str) -> None:
        if self.in_cell:
            self.current_cell_parts.append(data)


class ShakyoScraper:
    """
    前橋市社会福祉協議会 子育てサロンスクレイパー
    - ライブHTTP取得、任意のHTML文字列パース、シードデータ展開のすべてに対応
    """

    def __init__(self, base_url: str = DEFAULT_SHAKYO_URL, timeout: int = 10) -> None:
        self.base_url = base_url
        self.timeout = timeout

    def fetch_html(self, url: Optional[str] = None) -> str:
        """社協のサロン一覧HTMLをHTTP取得する"""
        target_url = url or self.base_url
        req = urllib.request.Request(
            target_url,
            headers={"User-Agent": "MaebashiKosodateBot/1.0 (+https://example.org)"},
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            charset = resp.headers.get_content_charset() or "utf-8"
            return resp.read().decode(charset, errors="replace")

    def parse_html(
        self,
        html: str,
        year: int,
        month: int,
        source_url: Optional[str] = None,
    ) -> list[RawEventRecord]:
        """
        社協サロン一覧のHTMLテーブルを解析し、指定年月の `RawEventRecord` リストを生成する。
        テーブルのカラム構成（例: [地区, サロン名, 開催日時/ルール, 会場, 対象/内容] 等）を自動判定する。
        """
        url = source_url or self.base_url
        parser = _ShakyoTableParser()
        parser.feed(html)

        records: list[RawEventRecord] = []
        for row in parser.rows:
            if len(row) < 2:
                continue
            # ヘッダー行をスキップ
            joined = " ".join(row)
            if any(h in joined for h in ("サロン名", "開催日時", "開催日")) and not re.search(
                r"[月火水木金土日]曜|毎月\d+日", joined
            ):
                continue

            # 行の中から開催ルールらしいセルを特定
            rule_idx: Optional[int] = None
            for idx, cell in enumerate(row):
                if expand_schedule_rule(cell, year, month) or re.search(
                    r"(毎月|毎週|偶数月|奇数月|第\s*[1-5１-５]|最終).*?[月火水木金土日]曜",
                    cell,
                ):
                    rule_idx = idx
                    break

            if rule_idx is None:
                continue

            rule_text = row[rule_idx]
            expanded = expand_schedule_rule(rule_text, year, month)
            if not expanded:
                continue

            # サロン名・会場・対象・説明を他セルから推定
            other_cells = [c for i, c in enumerate(row) if i != rule_idx and c]
            salon_name = other_cells[0] if other_cells else "子育てサロン"
            venue_name = other_cells[1] if len(other_cells) >= 2 else salon_name
            target_age = ""
            description_parts = [f"開催予定: {rule_text}"]

            for c in other_cells[2:]:
                if any(k in c for k in ("歳", "乳幼児", "未就学", "未就園", "親子", "対象")):
                    if not target_age:
                        target_age = c
                        continue
                description_parts.append(c)

            # もし salon_name が「東地区」など地区名で、venue_name 側にサロン名が入っている場合の補正
            if len(other_cells) >= 3 and re.fullmatch(r".{1,6}地区", salon_name):
                area_name = salon_name
                salon_name = other_cells[1]
                venue_name = other_cells[2]
                description_parts.insert(0, f"地区: {area_name}")

            facility = resolve_facility(venue_name) or resolve_facility(salon_name)
            requires_res: Optional[bool] = False
            if "要予約" in joined or "申込必要" in joined or "事前予約" in joined:
                requires_res = True

            for ev_date, start_time, end_time in expanded:
                records.append(
                    RawEventRecord(
                        source_type=SourceType.MAEBASHI_SHAKYO,
                        source_url=url,
                        raw_title=salon_name,
                        event_date=ev_date,
                        raw_venue_name=venue_name,
                        raw_start_time=start_time,
                        raw_end_time=end_time,
                        raw_description=" / ".join(description_parts),
                        raw_target_age=target_age or "乳幼児と保護者",
                        raw_categories=["子育てサロン", "交流", "社協"],
                        requires_reservation=requires_res,
                        address=facility.address if facility and facility.address else None,
                        is_cancelled="中止" in joined or "休止" in joined,
                        facility_hint_id=facility.id if facility else None,
                    )
                )

        return records

    def get_seed_records(
        self,
        year: int,
        month: int,
        salon_defs: Optional[ list[dict[str, str]] | tuple[dict[str, str], ...] ] = None,
    ) -> list[RawEventRecord]:
        """定義済みの前橋市社協子育てサロンデータから指定年月の `RawEventRecord` を展開する"""
        seeds = salon_defs if salon_defs is not None else SHAKYO_SALON_SEEDS
        records: list[RawEventRecord] = []

        for item in seeds:
            rule_text = item.get("rule_text", "")
            expanded = expand_schedule_rule(rule_text, year, month)
            if not expanded:
                continue

            venue_name = item.get("venue_name", "")
            hint_id = item.get("facility_hint_id") or None
            facility = resolve_facility(venue_name, hint_id=hint_id)
            req_text = item.get("requires_reservation", "")
            requires_res: Optional[bool] = (
                True
                if "要" in req_text and "不要" not in req_text
                else (False if "不要" in req_text else None)
            )

            for ev_date, start_time, end_time in expanded:
                records.append(
                    RawEventRecord(
                        source_type=SourceType.MAEBASHI_SHAKYO,
                        source_url=self.base_url,
                        raw_title=item.get("salon_name", "子育てサロン"),
                        event_date=ev_date,
                        raw_venue_name=venue_name,
                        raw_start_time=start_time,
                        raw_end_time=end_time,
                        raw_description=f"{item.get('description', '')}（開催ルール: {rule_text}）".strip(),
                        raw_target_age=item.get("target_age", "乳幼児と保護者"),
                        raw_categories=["子育てサロン", "交流", item.get("area", "")],
                        requires_reservation=requires_res,
                        address=item.get("address")
                        or (facility.address if facility else None),
                        is_cancelled=False,
                        facility_hint_id=facility.id if facility else hint_id,
                    )
                )

        return records

    def fetch_events(
        self,
        year: int,
        month: int,
        html: Optional[str] = None,
        use_seed_fallback: bool = True,
        use_live: bool = False,
    ) -> list[RawEventRecord]:
        """
        指定年月の社協子育てサロンイベント一覧を取得する。
        1. `html` 引数が渡された場合はそれをパース
        2. `use_live=True` の場合はライブHTTP取得を試行
        3. オフライン環境や取得結果が空で `use_seed_fallback=True` の場合はシードから生成
        """
        if html is not None:
            parsed = self.parse_html(html, year, month, source_url=self.base_url)
            if parsed or not use_seed_fallback:
                return parsed
            return self.get_seed_records(year, month)

        if use_live:
            try:
                live_html = self.fetch_html()
                parsed = self.parse_html(live_html, year, month, source_url=self.base_url)
                if parsed:
                    return parsed
            except (urllib.error.URLError, TimeoutError, OSError):
                pass

        if use_seed_fallback:
            return self.get_seed_records(year, month)
        return []
