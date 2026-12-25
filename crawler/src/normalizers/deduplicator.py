"""
生イベントレコード(RawEventRecord)の正規化および複数情報源間の名寄せ・統合(Entity Resolution)モジュール
"""
from __future__ import annotations

from datetime import time
import re
from typing import Optional
import unicodedata

from ..facilities import resolve_facility
from ..models import EventTag, NormalizedEvent, RawEventRecord, SourceType
from .age_normalizer import normalize_target_age
from .tag_classifier import classify_tags


# タイトルから除去する装飾語・ノイズパターン
_TITLE_NOISE_PATTERNS: tuple[str, ...] = (
    r"【[^】]*】",
    r"\[[^\]]*\]",
    r"第\s*\d+\s*回",
    r"\d+\s*月\s*(?:の|度|号)?",
    r"令和\s*\d+\s*年(?:度)?",
    r"20\d{2}\s*年(?:度)?",
    r"前橋市立?",
    r"子育てひろば",
    r"児童文化センター",
    r"すくすくこども館",
    r"(?:日吉|朝倉|大友|下小出|粕川|ふじみ|富士見)児童館",
    r"おやこのひろば",
    r"第二保育所",
    r"(?:の)?(?:お知らせ|ご案内|開催|募集|イベント|講座|教室|サロン)",
    r"[（(]\s*(?:午前|午後|第?\d+部|要予約|予約不要|当日受付|無料|参加無料)[^）)]*[）)]",
)

# 同一イベント判定用の同義語・共通ドメインキーワードグループ
_CANONICAL_EVENT_CONCEPTS: tuple[tuple[str, ...], ...] = (
    ("リトミック",),
    ("おはなし会", "お話会", "お話し会", "おはなしの会", "読み聞かせ", "よみきかせ", "絵本とわらべうた", "えほんの会"),
    ("ベビーマッサージ", "ベビマ"),
    ("身体測定", "発育測定", "身長体重測定", "おおきくなったかな"),
    ("誕生会", "お誕生会", "誕生日会", "お誕生日会", "バースデー"),
    ("手形アート", "足形アート", "手形足形", "手形・足形", "手形スタンプ"),
    ("子育てサロン", "サロン"),
    ("園庭開放", "校庭開放"),
    ("水遊び", "みずあそび", "プール遊び"),
    ("プラネタリウム",),
    ("離乳食", "離乳食教室", "離乳食講習"),
    ("育児相談", "子育て相談", "栄養相談", "歯科相談"),
    ("人形劇", "パネルシアター", "ペープサート"),
    ("バランスボール",),
    ("ベビーヨガ", "ママヨガ", "親子ヨガ", "ヨガ"),
    ("わらべうた", "おとあそび", "音あそび"),
    ("おしゃべり会", "おしゃべりサロン", "座談会"),
)


def _parse_time_str(raw_time: Optional[str]) -> Optional[time]:
    """時刻文字列（例: '10:00', '10時30分', '午後2時'）を datetime.time に変換する"""
    if not raw_time:
        return None
    norm = unicodedata.normalize("NFKC", raw_time).strip()
    if not norm:
        return None

    is_pm = "午後" in norm or "pm" in norm.lower()

    # HH:MM パターン
    m_colon = re.search(r"(\d{1,2})\s*[:：]\s*(\d{1,2})", norm)
    if m_colon:
        h = int(m_colon.group(1))
        m = int(m_colon.group(2))
        if is_pm and h < 12:
            h += 12
        if 0 <= h <= 23 and 0 <= m <= 59:
            return time(h, m)

    # HH時MM分 / HH時 パターン
    m_jp = re.search(r"(\d{1,2})\s*時(?:\s*(\d{1,2})\s*分)?", norm)
    if m_jp:
        h = int(m_jp.group(1))
        m = int(m_jp.group(2)) if m_jp.group(2) else 0
        if "半" in norm and not m_jp.group(2):
            m = 30
        if is_pm and h < 12:
            h += 12
        if 0 <= h <= 23 and 0 <= m <= 59:
            return time(h, m)

    return None


def _extract_time_range(
    raw_start: Optional[str], raw_end: Optional[str]
) -> tuple[Optional[time], Optional[time]]:
    """開始・終了時刻文字列から (start_time, end_time) を抽出する"""
    if raw_start and not raw_end:
        norm = unicodedata.normalize("NFKC", raw_start)
        parts = re.split(r"[〜~\-－ーから]", norm, maxsplit=1)
        if len(parts) == 2:
            st = _parse_time_str(parts[0])
            et = _parse_time_str(parts[1])
            if st is not None:
                return st, et
    return _parse_time_str(raw_start), _parse_time_str(raw_end)


def _detect_cancelled(title: str, description: str) -> bool:
    text = unicodedata.normalize("NFKC", f"{title} {description}")
    cancel_patterns = (
        "中止となりました",
        "開催中止",
        "雨天中止となりました",
        "本日は中止",
        "イベント中止",
        "【中止】",
        "[中止]",
        "中止のお知らせ",
        "満員のため受付終了",
        "キャンセル待ち受付終了",
    )
    for pat in cancel_patterns:
        if pat in text:
            return True
    # タイトル先頭や括弧内に「中止」と明記されている場合（「雨天中止」のような条件表記は除外）
    if re.search(r"(?:^|[【\[（(])\s*中止\s*(?:[】\]）)]|$)", text):
        return True
    return False


def _infer_requires_reservation(
    explicit_flag: Optional[bool], title: str, description: str
) -> Optional[bool]:
    if explicit_flag is not None:
        return explicit_flag
    text = unicodedata.normalize("NFKC", f"{title} {description}")
    if any(k in text for k in ("予約不要", "申込不要", "申込み不要", "当日直接", "当日受付", "自由参加", "出入り自由")):
        return False
    if any(k in text for k in ("要予約", "事前予約", "事前申込", "要申込", "予約制", "先着順・要")):
        return True
    return None


def _extract_core_title(title: str, venue_name: str = "") -> str:
    """タイトルから装飾語・記号・絵文字・会場名を除いたコア文字列を抽出する"""
    norm = unicodedata.normalize("NFKC", title or "").lower()
    if venue_name:
        norm_venue = unicodedata.normalize("NFKC", venue_name).lower()
        norm = norm.replace(norm_venue, "")

    for pat in _TITLE_NOISE_PATTERNS:
        norm = re.sub(pat, "", norm)

    # 記号・絵文字・空白を除去（ひらがな・カタカナ・漢字・英数字のみ残す）
    core = re.sub(r"[^\wぁ-んァ-ヶー一-龠々]", "", norm)
    return core.strip()


def _char_ngrams(text: str, n: int = 2) -> set[str]:
    if not text:
        return set()
    if len(text) < n:
        return {text}
    return {text[i : i + n] for i in range(len(text) - n + 1)}


def _jaccard_similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    ngrams_a = _char_ngrams(a, 2) | _char_ngrams(a, 1)
    ngrams_b = _char_ngrams(b, 2) | _char_ngrams(b, 1)
    intersection = len(ngrams_a & ngrams_b)
    union = len(ngrams_a | ngrams_b)
    return intersection / union if union > 0 else 0.0


def _time_to_minutes(t: time) -> int:
    return t.hour * 60 + t.minute


def _detect_am_pm_conflict(title1: str, title2: str) -> bool:
    """時刻未指定時にタイトル上で「午前」と「午後」、「1部」と「2部」等が明確に対立しているか判定"""
    t1 = unicodedata.normalize("NFKC", title1)
    t2 = unicodedata.normalize("NFKC", title2)
    if ("午前" in t1 and "午後" in t2) or ("午後" in t1 and "午前" in t2):
        return True
    if ("1部" in t1 and "2部" in t2) or ("2部" in t1 and "1部" in t2):
        return True
    return False


def _are_same_venue(ev1: NormalizedEvent, ev2: NormalizedEvent) -> bool:
    if ev1.facility_id and ev2.facility_id:
        return ev1.facility_id == ev2.facility_id
    v1 = re.sub(r"[\s　・()（）「」]+", "", unicodedata.normalize("NFKC", ev1.venue_name).lower())
    v2 = re.sub(r"[\s　・()（）「」]+", "", unicodedata.normalize("NFKC", ev2.venue_name).lower())
    if not v1 or not v2:
        return False
    return v1 == v2 or v1 in v2 or v2 in v1


def _are_times_compatible(ev1: NormalizedEvent, ev2: NormalizedEvent) -> bool:
    """
    開始時刻の差が30分以内、または片方が未指定（ただし午前/午後の明示的対立がない）か判定する。
    1時間以上離れている別枠イベント（午前の部10:00 vs 午後の部14:00等）は False を返す。
    """
    if ev1.start_time is not None and ev2.start_time is not None:
        diff = abs(_time_to_minutes(ev1.start_time) - _time_to_minutes(ev2.start_time))
        return diff <= 30

    if _detect_am_pm_conflict(ev1.title, ev2.title):
        return False

    return True


def _are_titles_similar(ev1: NormalizedEvent, ev2: NormalizedEvent) -> bool:
    """第2フィルタ：コア文字列の部分一致、共通イベント概念一致、または文字N-gram類似度による判定"""
    core1 = _extract_core_title(ev1.title, ev1.venue_name)
    core2 = _extract_core_title(ev2.title, ev2.venue_name)

    if core1 and core2:
        if core1 == core2:
            return True
        if len(core1) >= 2 and len(core2) >= 2 and (core1 in core2 or core2 in core1):
            return True

    # 共通イベントキーワード（同義語グループ含む）の一致チェック
    full1 = unicodedata.normalize("NFKC", f"{ev1.title} {ev1.summary}").lower()
    full2 = unicodedata.normalize("NFKC", f"{ev2.title} {ev2.summary}").lower()
    t1_norm = unicodedata.normalize("NFKC", ev1.title).lower()
    t2_norm = unicodedata.normalize("NFKC", ev2.title).lower()

    for concept_group in _CANONICAL_EVENT_CONCEPTS:
        in_ev1 = any(kw.lower() in t1_norm for kw in concept_group) or (
            len(core1) <= 4 and any(kw.lower() in full1 for kw in concept_group)
        )
        in_ev2 = any(kw.lower() in t2_norm for kw in concept_group) or (
            len(core2) <= 4 and any(kw.lower() in full2 for kw in concept_group)
        )
        if in_ev1 and in_ev2:
            return True

    # 文字N-gram Jaccard類似度
    sim = _jaccard_similarity(core1, core2)
    if sim >= 0.35:
        return True

    return False


def _build_dedup_key(
    facility_id: Optional[str],
    venue_name: str,
    event_date_iso: str,
    start_time: Optional[time],
    title: str,
) -> str:
    fac_key = facility_id or re.sub(r"\W+", "", unicodedata.normalize("NFKC", venue_name).lower()) or "unknown"
    time_key = start_time.strftime("%H%M") if start_time else "any"
    core = _extract_core_title(title, venue_name)[:16] or "event"
    return f"{fac_key}:{event_date_iso}:{time_key}:{core}"


def normalize_record(raw: RawEventRecord) -> NormalizedEvent:
    """RawEventRecord を正規化して NormalizedEvent に変換する"""
    facility = resolve_facility(raw.raw_venue_name, hint_id=raw.facility_hint_id)
    facility_id = facility.id if facility else raw.facility_hint_id
    venue_name = (
        facility.official_name
        if facility
        else (unicodedata.normalize("NFKC", raw.raw_venue_name).strip() or "前橋市内")
    )
    address = raw.address or (facility.address if facility and facility.address else None)

    start_time, end_time = _extract_time_range(raw.raw_start_time, raw.raw_end_time)
    age_res = normalize_target_age(raw.raw_target_age, raw.raw_description, raw.event_date)
    tags = classify_tags(raw.raw_title, raw.raw_description, raw.raw_categories)

    clean_title = unicodedata.normalize("NFKC", raw.raw_title).strip() or "子育てイベント"
    clean_summary = unicodedata.normalize("NFKC", raw.raw_description).strip()
    is_cancelled = raw.is_cancelled or _detect_cancelled(clean_title, clean_summary)
    requires_reservation = _infer_requires_reservation(
        raw.requires_reservation, clean_title, clean_summary
    )

    dedup_key = _build_dedup_key(
        facility_id=facility_id,
        venue_name=venue_name,
        event_date_iso=raw.event_date.isoformat(),
        start_time=start_time,
        title=clean_title,
    )

    initial_sub_urls: list[str] = []
    for u in raw.sub_source_urls:
        if u and u != raw.source_url and u not in initial_sub_urls:
            initial_sub_urls.append(u)

    event = NormalizedEvent(
        id=NormalizedEvent.create_id(),
        facility_id=facility_id,
        dedup_key=dedup_key,
        title=clean_title,
        summary=clean_summary,
        event_date=raw.event_date,
        start_time=start_time,
        end_time=end_time,
        venue_name=venue_name,
        min_age_months=age_res.min_age_months,
        max_age_months=age_res.max_age_months,
        is_age_ambiguous=age_res.is_age_ambiguous,
        target_age_raw_text=raw.raw_target_age.strip() or age_res.normalized_note,
        requires_reservation=requires_reservation,
        tags=tags,
        primary_source_url=raw.source_url,
        sub_source_urls=initial_sub_urls,
        address=address,
        is_cancelled=is_cancelled,
    )
    event.validate()
    return event


def _merge_two_events(
    primary: NormalizedEvent,
    secondary: NormalizedEvent,
    promote_secondary_as_city_hp: bool = False,
) -> NormalizedEvent:
    """2つの同一イベントレコードをマージルールに従って統合する"""
    if promote_secondary_as_city_hp:
        # MAEBASHI_CITY_HP をプライマリURLとして優先しつつ、既存IDを維持
        old_primary_url = primary.primary_source_url
        primary.primary_source_url = secondary.primary_source_url
        if old_primary_url and old_primary_url != primary.primary_source_url:
            if old_primary_url not in primary.sub_source_urls:
                primary.sub_source_urls.append(old_primary_url)
    else:
        if (
            secondary.primary_source_url
            and secondary.primary_source_url != primary.primary_source_url
            and secondary.primary_source_url not in primary.sub_source_urls
        ):
            primary.sub_source_urls.append(secondary.primary_source_url)

    for url in secondary.sub_source_urls:
        if url and url != primary.primary_source_url and url not in primary.sub_source_urls:
            primary.sub_source_urls.append(url)

    # 片方で is_cancelled=True なら True に更新
    if secondary.is_cancelled:
        primary.is_cancelled = True

    # 年齢レンジの補完：明確な方（is_age_ambiguous=False）を採用
    if primary.is_age_ambiguous and not secondary.is_age_ambiguous:
        primary.min_age_months = secondary.min_age_months
        primary.max_age_months = secondary.max_age_months
        primary.is_age_ambiguous = False
        if secondary.target_age_raw_text:
            primary.target_age_raw_text = secondary.target_age_raw_text
    elif not primary.is_age_ambiguous and not secondary.is_age_ambiguous:
        if primary.min_age_months is None and secondary.min_age_months is not None:
            primary.min_age_months = secondary.min_age_months
        if primary.max_age_months is None and secondary.max_age_months is not None:
            primary.max_age_months = secondary.max_age_months
        if (
            primary.min_age_months is not None
            and primary.max_age_months is not None
            and primary.min_age_months > primary.max_age_months
        ):
            primary.min_age_months, primary.max_age_months = (
                primary.max_age_months,
                primary.min_age_months,
            )

    # タグのマージ（重複除去・順序維持）
    merged_tags: list[EventTag] = list(primary.tags)
    for t in secondary.tags:
        if t not in merged_tags:
            merged_tags.append(t)
    primary.tags = merged_tags

    # 時刻・住所・予約フラグ・説明文の欠損補完
    if primary.start_time is None and secondary.start_time is not None:
        primary.start_time = secondary.start_time
    if primary.end_time is None and secondary.end_time is not None:
        primary.end_time = secondary.end_time
    if not primary.facility_id and secondary.facility_id:
        primary.facility_id = secondary.facility_id
    if not primary.address and secondary.address:
        primary.address = secondary.address
    if primary.requires_reservation is None and secondary.requires_reservation is not None:
        primary.requires_reservation = secondary.requires_reservation
    if len(secondary.summary) > len(primary.summary):
        primary.summary = secondary.summary

    primary.validate()
    return primary


def deduplicate_and_merge_events(records: list[RawEventRecord]) -> list[NormalizedEvent]:
    """
    複数ソースから収集した RawEventRecord リストを正規化し、
    同一会場・同一日・近接開始時刻・類似タイトルのイベントを名寄せ統合する。
    """
    merged_list: list[NormalizedEvent] = []
    merged_source_types: list[SourceType] = []

    for raw in records:
        candidate = normalize_record(raw)
        matched_idx: Optional[int] = None

        for idx, existing in enumerate(merged_list):
            # 第1フィルタ（ブロッキング）：会場一致 ＆ 開催日一致 ＆ 開始時刻差30分以内
            if existing.event_date != candidate.event_date:
                continue
            if not _are_same_venue(existing, candidate):
                continue
            if not _are_times_compatible(existing, candidate):
                continue

            # 第2フィルタ（タイトル・内容類似度）
            if _are_titles_similar(existing, candidate):
                matched_idx = idx
                break

        if matched_idx is None:
            merged_list.append(candidate)
            merged_source_types.append(raw.source_type)
        else:
            promote_city_hp = (
                raw.source_type == SourceType.MAEBASHI_CITY_HP
                and merged_source_types[matched_idx] != SourceType.MAEBASHI_CITY_HP
            )
            _merge_two_events(
                merged_list[matched_idx],
                candidate,
                promote_secondary_as_city_hp=promote_city_hp,
            )
            if promote_city_hp:
                merged_source_types[matched_idx] = SourceType.MAEBASHI_CITY_HP

    return merged_list
