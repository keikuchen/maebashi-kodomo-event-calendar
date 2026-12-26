"""
対象年齢テキストの解析・月齢レンジ正規化および子どもの月齢マッチングモジュール
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import re
from typing import Optional, Union
import unicodedata

from ..models import NormalizedEvent


@dataclass
class AgeRangeResult:
    min_age_months: Optional[int]
    max_age_months: Optional[int]
    is_age_ambiguous: bool
    normalized_note: str


# 発達マイルストーンと月齢の対応表
_MILESTONE_MONTHS: tuple[tuple[str, int], ...] = (
    ("首すわり", 4),
    ("首がすわ", 4),
    ("首が据わ", 4),
    ("首のすわ", 4),
    ("首の座", 4),
    ("首据わり", 4),
    ("寝返り", 5),
    ("ねがえり", 5),
    ("おすわり", 7),
    ("お座り", 7),
    ("腰すわり", 7),
    ("腰がすわ", 7),
    ("ずりばい", 8),
    ("ズリバイ", 8),
    ("ハイハイ", 8),
    ("はいはい", 8),
    ("つかまり立ち", 10),
    ("つたい歩き", 10),
    ("伝い歩き", 10),
    ("歩行前", 11),
    ("よちよち歩き", 12),
    ("よちよち", 12),
    ("あんよ", 12),
    ("ひとり歩き", 12),
    ("一人歩き", 12),
    ("歩き始め", 12),
    ("歩ける", 12),
)

_AMBIGUOUS_KEYWORDS: tuple[str, ...] = (
    "どなたでも",
    "だれでも",
    "誰でも",
    "関心のある方",
    "興味のある方",
    "子育て中の親子",
    "子育て中の方",
    "子育て家庭",
    "全年齢",
    "年齢制限なし",
    "制限なし",
    "市民",
    "ご家族",
)


def _extract_age_text_from_description(description: str) -> str:
    if not description:
        return ""
    norm_desc = unicodedata.normalize("NFKC", description)
    patterns = [
        r"(?:対象年齢|対象者|対象)\s*[：:・は]\s*([^\n。]+)",
        r"((?:生後\d+[ヶかカ箇]?月|0歳|1歳|2歳|3歳|4歳|5歳|未就学児|未就園児|乳幼児|首すわり|ハイハイ|よちよち|年少|年中|年長|小学生)[^\n。]{0,30})",
    ]
    for pat in patterns:
        m = re.search(pat, norm_desc)
        if m:
            return m.group(1).strip()
    return ""


def _parse_bound_token(token: str, is_upper: bool) -> Optional[int]:
    """単一の年齢・月齢・発達段階トークンを月齢(int)に変換する"""
    t = unicodedata.normalize("NFKC", token).strip()
    if not t:
        return None

    # 1. マイルストーン表記
    # ただし上限解析(is_upper=True)で「首が据わった0歳」のように明示年齢が併記されている場合は年齢側を優先する
    has_explicit_age = bool(re.search(r"\d+\s*(?:歳|才|ヶ月|か月|カ月|箇月|月齢)", t))
    if not (is_upper and has_explicit_age):
        for kw, months in _MILESTONE_MONTHS:
            if kw in t:
                # 単独の「歩ける子」は下限(12ヶ月〜)であり、12ヶ月ちょうどに限定しない
                if is_upper and kw == "歩ける" and not any(k in t for k in ("まで", "未満", "前")):
                    return None
                return months

    # 2. 学年・区分表記
    if "未就学" in t or "就学前" in t or "入学前" in t:
        return 71 if is_upper else 0
    if "未就園" in t or "入園前" in t or "就園前" in t or "登園前" in t:
        return 35 if is_upper else 0
    if "乳幼児" in t:
        return 71 if is_upper else 0
    if "乳児" in t or "赤ちゃん" in t or "ベビー" in t:
        return 11 if is_upper else 0
    if "年少" in t:
        return 47 if is_upper else 36
    if "年中" in t:
        return 59 if is_upper else 48
    if "年長" in t:
        return 71 if is_upper else 60
    # 「小中学生」表記（小学1年=6歳=72ヶ月 〜 中学3年=14歳11ヶ月=179ヶ月）
    if "小中学生" in t or "小・中学生" in t:
        return 179 if is_upper else 72
    # 「小学校3年生」「小学1年」「市内在学1年生」などの学年表記（1年生=6歳=72〜83ヶ月 〜 6年生=11歳=132〜143ヶ月）
    m_elem = re.search(r"(?:小学(?:校)?|市内在学)\s*([1-6])\s*年生?", t)
    if m_elem:
        grade = int(m_elem.group(1))
        return (grade + 6) * 12 - 1 if is_upper else (grade + 5) * 12
    # 「中学校1年生」「中学3年」などの学年表記（1年生=12歳=144〜155ヶ月 〜 3年生=14歳=168〜179ヶ月）
    m_jr = re.search(r"中学(?:校)?\s*([1-3])\s*年生?", t)
    if m_jr:
        grade = int(m_jr.group(1))
        return (grade + 12) * 12 - 1 if is_upper else (grade + 11) * 12
    if "小学生" in t or "学童" in t:
        return 143 if is_upper else 72
    if "中学生" in t:
        return 179 if is_upper else 144
    if "妊婦" in t or "マタニティ" in t or "プレママ" in t:
        return 0

    # 3. 「N歳Mヶ月」表記
    m_ym = re.search(r"(\d+)\s*(?:歳|才)\s*(\d+)\s*(?:ヶ月|か月|カ月|箇月|月)", t)
    if m_ym:
        years = int(m_ym.group(1))
        months = int(m_ym.group(2))
        total = years * 12 + months
        if is_upper and ("未満" in t):
            return max(0, total - 1)
        return total

    # 4. 「N歳半」表記
    m_half = re.search(r"(\d+)\s*(?:歳|才)\s*半", t)
    if m_half:
        years = int(m_half.group(1))
        total = years * 12 + 6
        if is_upper and ("未満" in t):
            return max(0, total - 1)
        return total

    # 5. 「生後Mヶ月」「Mヶ月」表記（「8月6日」のような暦日は誤認しない）
    m_mo = re.search(r"(?:生後)?\s*(\d+)\s*(?:ヶ月|か月|カ月|箇月|月齢)", t)
    if not m_mo:
        m_mo = re.search(r"生後\s*(\d+)\s*月(?!\s*\d)", t)
    if m_mo:
        months = int(m_mo.group(1))
        if is_upper and ("未満" in t):
            return max(0, months - 1)
        return months

    # 6. 「N歳未満」「N歳児」「N歳」表記
    m_yr = re.search(r"(\d+)\s*(?:歳|才)", t)
    if m_yr:
        years = int(m_yr.group(1))
        if "未満" in t or "になるまで" in t or "誕生日前" in t:
            return max(0, years * 12 - 1) if is_upper else 0
        if is_upper:
            # 日本の行政・保育表記で上限の「3歳児」「3歳」は 3歳11ヶ月(47ヶ月) を指す
            return (years + 1) * 12 - 1
        return years * 12

    # 7. 明示数値がない単独の「幼児」表記（例: 「3歳の幼児」は上で 47ヶ月 として解決済み）
    if "幼児" in t:
        return 71 if is_upper else 36

    return None


def normalize_target_age(
    raw_target_age: str,
    raw_description: str = "",
    event_date: Optional[date] = None,
) -> AgeRangeResult:
    """
    日本語の対象年齢テキストを解析し、月齢レンジ (AgeRangeResult) に正規化する。
    """
    source_text = (raw_target_age or "").strip()
    if not source_text:
        source_text = _extract_age_text_from_description(raw_description)

    norm = unicodedata.normalize("NFKC", source_text).strip()
    if not norm:
        return AgeRangeResult(
            min_age_months=None,
            max_age_months=None,
            is_age_ambiguous=True,
            normalized_note="対象年齢表記なし",
        )

    # 明確な具体的な数値・区分表記がなく、曖昧キーワードのみで構成される場合は即座に ambiguous とする
    has_specific_age_indicator = bool(
        re.search(
            r"\d+\s*(?:歳|才|ヶ月|か月|カ月|箇月|月齢)|(?:小学(?:校)?|市内在学)\s*[1-6]\s*年生?|中学(?:校)?\s*[1-3]\s*年生?|小・?中学生|未就学|就学前|入学前|未就園|入園前|就園前|登園前|乳幼児|乳児|赤ちゃん|ベビー|年少|年中|年長|幼児|小学生|中学生|学童|妊婦|マタニティ|プレママ",
            norm,
        )
        or any(kw in norm for kw, _ in _MILESTONE_MONTHS)
    )
    if not has_specific_age_indicator and any(amb in norm for amb in _AMBIGUOUS_KEYWORDS):
        return AgeRangeResult(
            min_age_months=None,
            max_age_months=None,
            is_age_ambiguous=True,
            normalized_note=norm,
        )

    # 括弧内の補足に具体的な年齢がある場合（例: 「幼児(3歳~5歳)」）も活かしつつ解析する
    # まず範囲表現（〜, ~, から, -, －）が含まれているか確認（複数レンジ併記にも対応）
    range_pairs: list[tuple[str, str]] = []
    # もし括弧内に具体的な年齢範囲がある場合（例: 幼児（3歳〜5歳））は括弧内を優先
    # ただし「(令和8年8月6日～12月5日生まれ)」のような生年月日レンジは月齢範囲として誤認しないよう除外
    paren_range_match = re.search(
        r"[（(]([^（）()]+?(?:〜|~|から|\-|－)[^（）()]+?)[）)]",
        norm,
    )
    if paren_range_match:
        inner = paren_range_match.group(1)
        is_birthdate_note = bool(
            "生まれ" in inner or re.search(r"\d+\s*月\s*\d+\s*日", inner)
        )
        if not is_birthdate_note:
            inner_m = re.search(r"(.+?)\s*(?:〜|~|から|\-|－)\s*(.+)", inner)
            if inner_m:
                range_pairs.append((inner_m.group(1).strip(), inner_m.group(2).strip()))

    if not range_pairs:
        for rm in re.finditer(
            r"([^〜~\-－()（）\n、,]+?)\s*(?:〜|~|から|より|\-|－|ー)\s*([^〜~\-－()（）\n、,]+)",
            norm,
        ):
            range_pairs.append((rm.group(1).strip(), rm.group(2).strip()))

    if range_pairs:
        parsed_mins: list[int] = []
        parsed_maxs: list[int] = []
        has_open_upper = False
        for left_raw, right_raw in range_pairs:
            # 「小学校3年生〜6年生」「市内在学1年生〜4年生」「中学1年生〜3年生」のように右側の学校種が省略されている場合の補完
            if re.search(r"(?:小学(?:校)?|市内在学)\s*[1-6]\s*年生?", left_raw) and re.match(r"^[1-6]\s*年生?", right_raw):
                right_raw = "小学" + right_raw
            elif re.search(r"中学(?:校)?\s*[1-3]\s*年生?", left_raw) and re.match(r"^[1-3]\s*年生?", right_raw):
                right_raw = "中学" + right_raw
            # 「生後2ヶ月〜8ヶ月」のように右側に単位が省略されている場合の補完
            if re.fullmatch(r"\d+", right_raw):
                if re.search(r"ヶ月|か月|カ月|箇月", left_raw):
                    right_raw = right_raw + "ヶ月"
                elif re.search(r"歳|才", left_raw):
                    right_raw = right_raw + "歳"
            # 「0〜3歳」「主に0〜3歳」「2〜8ヶ月」のように左側に単位が省略されている場合の補完
            if re.search(r"\d+$", left_raw) and not re.search(r"歳|才|ヶ月|か月|カ月|箇月|年生?", left_raw):
                if re.search(r"ヶ月|か月|カ月|箇月", right_raw):
                    left_raw = left_raw + "ヶ月"
                elif re.search(r"歳|才", right_raw):
                    left_raw = left_raw + "歳"

            lo_m = _parse_bound_token(left_raw, is_upper=False)
            hi_m = _parse_bound_token(right_raw, is_upper=True)
            if lo_m is None and hi_m is None:
                continue
            if lo_m is not None and hi_m is None:
                if "未就園" in norm:
                    hi_m = 35
                elif "未就学" in norm or "就学前" in norm:
                    hi_m = 71
                else:
                    has_open_upper = True
            if lo_m is not None and hi_m is not None and lo_m > hi_m:
                lo_m, hi_m = hi_m, lo_m
            if lo_m is not None:
                parsed_mins.append(lo_m)
            if hi_m is not None:
                parsed_maxs.append(hi_m)

        if parsed_mins or parsed_maxs:
            min_m = min(parsed_mins) if parsed_mins else None
            max_m = None if has_open_upper else (max(parsed_maxs) if parsed_maxs else None)
            if min_m is not None and max_m is not None and min_m > max_m:
                min_m, max_m = max_m, min_m
            return AgeRangeResult(
                min_age_months=min_m,
                max_age_months=max_m,
                is_age_ambiguous=False,
                normalized_note=norm,
            )

    # 「○○以上」「○○〜」の片側下限パターン
    m_above = re.search(r"(.+?)(?:以上|〜|~|から)\s*$", norm)
    if m_above or "以上" in norm:
        m_ab = re.search(r"([^、,・/／\s]+?)以上", norm)
        token_ab = m_ab.group(1) if m_ab else (m_above.group(1) if m_above else norm)
        min_m = _parse_bound_token(token_ab, is_upper=False)
        if min_m is not None:
            max_m = None
            if "未就学" in norm or "就学前" in norm:
                max_m = 71
            elif "未就園" in norm:
                max_m = 35
            return AgeRangeResult(
                min_age_months=min_m,
                max_age_months=max_m,
                is_age_ambiguous=False,
                normalized_note=norm,
            )

    # 「○○未満」「○○以下」「○○まで」の上限パターン
    m_below = re.search(r"([^、,・/／\s]+?(?:未満|以下|まで))", norm)
    if m_below:
        token_bl = m_below.group(1)
        max_m = _parse_bound_token(token_bl, is_upper=True)
        if max_m is not None:
            # 下限となるマイルストーン等が併記されていないか確認
            min_m = 0
            for kw, m_val in _MILESTONE_MONTHS:
                if kw in norm:
                    min_m = m_val
                    break
            return AgeRangeResult(
                min_age_months=min_m,
                max_age_months=max_m,
                is_age_ambiguous=False,
                normalized_note=norm,
            )

    # 複数トークン併記（例: 「妊婦さん・0歳児親子」「0歳・1歳児」「年少・年中・年長」）
    tokens = [t.strip() for t in re.split(r"[・、,/／＆&＋+と及びおよび\s]+", norm) if t.strip()]
    mins: list[int] = []
    maxs: list[int] = []
    for tok in tokens:
        lo = _parse_bound_token(tok, is_upper=False)
        hi = _parse_bound_token(tok, is_upper=True)
        if lo is not None:
            mins.append(lo)
        if hi is not None:
            maxs.append(hi)

    if mins or maxs:
        min_m = min(mins) if mins else 0
        max_m = max(maxs) if maxs else None
        return AgeRangeResult(
            min_age_months=min_m,
            max_age_months=max_m,
            is_age_ambiguous=False,
            normalized_note=norm,
        )

    # 単一トークン全体での再評価
    lo_all = _parse_bound_token(norm, is_upper=False)
    hi_all = _parse_bound_token(norm, is_upper=True)
    if lo_all is not None or hi_all is not None:
        return AgeRangeResult(
            min_age_months=lo_all if lo_all is not None else 0,
            max_age_months=hi_all,
            is_age_ambiguous=False,
            normalized_note=norm,
        )

    # 曖昧表現または判定不能な場合
    return AgeRangeResult(
        min_age_months=None,
        max_age_months=None,
        is_age_ambiguous=True,
        normalized_note=norm,
    )


def calculate_age_months(birth_date: date, target_date: date) -> int:
    """開催日（target_date）時点での正確な月齢を計算する"""
    months = (target_date.year - birth_date.year) * 12 + (target_date.month - birth_date.month)
    if target_date.day < birth_date.day:
        months -= 1
    return max(0, months)


def match_event_for_children(
    event: NormalizedEvent,
    children: list[Union[tuple[str, date], date]],
    include_ambiguous: bool = True,
) -> tuple[bool, list[str]]:
    """
    ある NormalizedEvent がユーザーの子どもリストに対して表示対象となるか、
    およびどの子どもが対象かを判定する。

    Returns:
        (表示すべきか: bool, マッチした子どものラベル名リスト: list[str])
    """
    normalized_children: list[tuple[str, date]] = []
    for idx, item in enumerate(children):
        if isinstance(item, tuple):
            normalized_children.append((item[0], item[1]))
        else:
            normalized_children.append((f"子ども{idx + 1}", item))

    if event.is_age_ambiguous:
        if not include_ambiguous:
            return (False, [])
        return (True, [label for label, _ in normalized_children])

    if not normalized_children:
        return (True, [])

    matched_labels: list[str] = []
    for label, bdate in normalized_children:
        age_m = calculate_age_months(bdate, event.event_date)
        if event.min_age_months is not None and age_m < event.min_age_months:
            continue
        if event.max_age_months is not None and age_m > event.max_age_months:
            continue
        matched_labels.append(label)

    return (len(matched_labels) > 0, matched_labels)
