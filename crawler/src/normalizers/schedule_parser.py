"""
日本語の開催時刻レンジ抽出および定期開催ルール（「毎月第3水曜日」「最終金曜日」「毎週木曜日」等）展開モジュール
"""
from __future__ import annotations

import calendar
from datetime import date
import re
from typing import Optional
import unicodedata


WEEKDAY_MAP: dict[str, int] = {
    "月": 0,
    "火": 1,
    "水": 2,
    "木": 3,
    "金": 4,
    "土": 5,
    "日": 6,
}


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
