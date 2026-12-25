"""
前橋市社会福祉協議会「子育てサロン一覧表」PDF コレクター
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from html import unescape
import re
from typing import Optional
import unicodedata
import urllib.parse

from ..facilities import resolve_facility
from ..models import RawEventRecord, SourceType
from ..pdf_text import extract_pdf_positioned_spans
from ..normalizers.schedule_parser import expand_schedule_rule
from .common import (
    _build_related_links,
    _http_get_bytes,
    _http_get_text,
    _iter_year_months,
    _scrub_pii,
    _strip_html,
)

SHAKYO_KOSODATE_SALON_PAGE_URL = "https://www.mae-shakyo.or.jp/kodomo/folder108/kosodate_salon.html"

# 前橋市社会福祉協議会『子育てサロン一覧表』掲載サロンの公式確認済み関連リンク
# （サロン名正規化キー -> 関連URLタプル。今後アカウント・公式サイトが見つかり次第追記可能）
SHAKYO_SALON_RELATED_LINKS: dict[str, tuple[str, ...]] = {
    "下川淵地区子育てサロン": ("https://www.instagram.com/simokawafuchi_kosodatesalon/",),
    "まちなか子育てサロン": ("https://www.instagram.com/omotyahakuroda/",),
    "子育てサロン ゆるいく": ("https://www.facebook.com/yuruikugunma/",),
    "サマンサ": ("https://www.npo-ccm.org/",),
    "堀之下ベース": ("https://horinoshita.com/",),
}


@dataclass
class ShakyoSalonRow:
    """前橋市社会福祉協議会『子育てサロン一覧表』PDF の1行データ"""
    no: str = ""
    area: str = ""
    salon_name: str = ""
    venue_name: str = ""
    schedule_rule: str = ""
    time_text: str = ""
    target_age: str = ""
    organizer: str = ""


def _clean_pdf_cell_text(text: str) -> str:
    """PDF セル内の半角カナ・全角スペース・カタカナ直後のハイフン誤表記等を読みやすく整形する"""
    if not text:
        return ""
    norm = unicodedata.normalize("NFKC", text)
    norm = re.sub(r"([ァ-ヶ])-", r"\1ー", norm)
    norm = norm.replace("‘", "'").replace("’", "'")
    return " ".join(norm.split()).strip()


def find_shakyo_salon_pdf_url(html: str, base_url: str = SHAKYO_KOSODATE_SALON_PAGE_URL) -> Optional[str]:
    """前橋市社協『子育てサロン』ページ HTML から最新の『子育てサロン一覧表』PDF URL を抽出する"""
    pdf_candidates: list[tuple[str, str]] = []
    for href, raw_label in re.findall(r'<a[^>]+href=["\']([^"\']+\.pdf[^"\']*)["\'][^>]*>(.*?)</a>', html, re.S | re.I):
        abs_url = urllib.parse.urljoin(base_url, unescape(href).strip())
        label = _strip_html(raw_label)
        pdf_candidates.append((label, abs_url))

    for label, url in pdf_candidates:
        if "子育てサロン" in label or "一覧" in label:
            return url
    return pdf_candidates[0][1] if pdf_candidates else None


def parse_shakyo_salon_pdf_rows(pdf_bytes: bytes) -> list[ShakyoSalonRow]:
    """
    前橋市社会福祉協議会『子育てサロン一覧表』PDF から座標付きスパンを抽出し、
    ヘッダ列（No / 地区 / サロン名 / 実施場所 / 実施固定日 / 実施時間 / 対象者 / 主体名）の
    X座標を基準に各行を構造化する（空セルがあっても列ズレしない）。
    """
    header_key_map = {
        "No": "no",
        "地区": "area",
        "サロン名": "salon_name",
        "実施場所": "venue_name",
        "実施固定日": "schedule_rule",
        "実施時間": "time_text",
        "対象者": "target_age",
        "主体名": "organizer",
    }

    rows: list[ShakyoSalonRow] = []
    for page_spans in extract_pdf_positioned_spans(pdf_bytes):
        if not page_spans:
            continue

        # 1. Y座標ごとにグループ化（上位＝Y大から降順）
        y_groups: list[tuple[float, list[tuple[float, str]]]] = []
        for x, y, text in page_spans:
            placed = False
            for idx, (gy, items) in enumerate(y_groups):
                if abs(y - gy) <= 4.0:
                    items.append((x, text))
                    placed = True
                    break
            if not placed:
                y_groups.append((y, [(x, text)]))
        y_groups.sort(key=lambda g: g[0], reverse=True)

        # 2. ヘッダ行を検出して各列の X 開始座標を確定
        col_defs: list[tuple[float, str]] = []
        header_y: Optional[float] = None
        for gy, items in y_groups:
            matched_cols: list[tuple[float, str]] = []
            for x, text in sorted(items, key=lambda t: t[0]):
                norm_hdr = re.sub(r"[\s　]+", "", unicodedata.normalize("NFKC", text))
                if norm_hdr in header_key_map:
                    matched_cols.append((x, header_key_map[norm_hdr]))
            if len(matched_cols) >= 5:
                col_defs = sorted(matched_cols, key=lambda c: c[0])
                header_y = gy
                break

        if not col_defs or header_y is None:
            continue

        # 3. ヘッダより下の各行を列X座標へマッピング
        for gy, items in y_groups:
            if gy >= header_y - 2.0:
                continue
            cell_map: dict[str, list[str]] = {field_name: [] for _, field_name in col_defs}
            for x, text in sorted(items, key=lambda t: t[0]):
                # 左揃え列（idx >= 1）はヘッダXの -3pt 以降で一致、それ未満は先頭列 (No)
                assigned = col_defs[0][1]
                for col_x, field_name in col_defs[1:]:
                    if x >= col_x - 3.0:
                        assigned = field_name
                    else:
                        break
                cell_map[assigned].append(text)

            row = ShakyoSalonRow(
                no=_clean_pdf_cell_text("".join(cell_map.get("no", []))),
                area=_clean_pdf_cell_text("".join(cell_map.get("area", []))),
                salon_name=_clean_pdf_cell_text("".join(cell_map.get("salon_name", []))),
                venue_name=_clean_pdf_cell_text("".join(cell_map.get("venue_name", []))),
                schedule_rule=_clean_pdf_cell_text("".join(cell_map.get("schedule_rule", []))),
                time_text=_clean_pdf_cell_text("".join(cell_map.get("time_text", []))),
                target_age=_clean_pdf_cell_text("".join(cell_map.get("target_age", []))),
                organizer=_clean_pdf_cell_text("".join(cell_map.get("organizer", []))),
            )
            if row.salon_name:
                rows.append(row)

    return rows


def _is_new_year_closure(d: date) -> bool:
    """公共施設・公民館が休館となる年末年始期間（12/29〜1/3）を判定する"""
    return (d.month == 12 and d.day >= 29) or (d.month == 1 and d.day <= 3)


def _format_shakyo_salon_title(row: ShakyoSalonRow) -> str:
    """カレンダー上で内容がすぐ伝わるよう、必要に応じて地区・子育てサロン表記を補完する"""
    name = row.salon_name.strip()
    if name == "子育てひろば":
        return f"【{row.area}地区】{name}" if row.area else name
    if any(k in name for k in ("子育て", "サロン", "サークル")):
        return name
    if row.area:
        return f"【{row.area}地区】子育てサロン「{name}」"
    return f"子育てサロン「{name}」"


def collect_shakyo_kosodate_salon_pdf(
    window_start: date,
    window_end: date,
) -> list[RawEventRecord]:
    """
    4. 前橋市社会福祉協議会『子育てサロン』公式ページから最新の『子育てサロン一覧表』PDF を取得し、
    定期開催固定日（第N曜日・最終曜日・毎週曜日）を対象ウィンドウ内の開催日へ展開する。
    """
    page_html = _http_get_text(SHAKYO_KOSODATE_SALON_PAGE_URL)
    pdf_url = find_shakyo_salon_pdf_url(page_html, base_url=SHAKYO_KOSODATE_SALON_PAGE_URL)
    if not pdf_url:
        return []

    pdf_bytes = _http_get_bytes(pdf_url)
    salon_rows = parse_shakyo_salon_pdf_rows(pdf_bytes)
    if not salon_rows:
        return []

    year_months = _iter_year_months(window_start, window_end)
    records: list[RawEventRecord] = []

    for row in salon_rows:
        # 会場や開催固定日が空欄、または不定期（「土日祝」等）のサロンは誤予定を防ぐためスキップ
        if not row.venue_name or not row.schedule_rule:
            continue
        rule_combined = f"{row.schedule_rule} {row.time_text}".strip()

        expanded: list[tuple[date, Optional[str], Optional[str]]] = []
        for yr, mo in year_months:
            for ev_date, st, et in expand_schedule_rule(rule_combined, yr, mo):
                if window_start <= ev_date <= window_end and not _is_new_year_closure(ev_date):
                    expanded.append((ev_date, st, et))

        if not expanded:
            continue

        # 複数会場併記（「・」「、」）や細かな室名付きの場合は元の表記を残しつつ住所・施設IDのみ補完
        is_multi_venue = ("・" in row.venue_name) or ("、" in row.venue_name) or ("他" in row.venue_name)
        facility = resolve_facility(row.venue_name)
        venue_name = row.venue_name if (is_multi_venue or facility is None) else facility.official_name
        address = facility.address if (facility and facility.address and not is_multi_venue) else None
        facility_hint_id = facility.id if (facility and not is_multi_venue) else None

        title = _format_shakyo_salon_title(row)
        schedule_display = f"{row.schedule_rule} {row.time_text}".strip()
        summary_lines = [
            f"{row.area}地区の子育てサロンです。" if row.area else "地域の子育てサロンです。",
            "",
            f"開催目安: {schedule_display}",
        ]
        if is_multi_venue:
            summary_lines.append(f"実施場所: {row.venue_name}")
        if row.organizer:
            summary_lines.append(f"主体: {_scrub_pii(row.organizer)}")
        summary_lines.append(
            "※定期開催予定のため、祝日・年末年始・天候等により変更または休止となる場合があります。最新の開催状況は主催者のSNS・公式サイトや地域の公民館報等でご確認ください。"
        )
        description = "\n".join(summary_lines)

        categories = ["子育てサロン"]
        if row.area:
            categories.append(f"{row.area}地区")

        salon_extra_urls = list(SHAKYO_SALON_RELATED_LINKS.get(row.salon_name.strip(), ()))
        sub_links = _build_related_links(
            primary_url=SHAKYO_KOSODATE_SALON_PAGE_URL,
            facility=facility if not is_multi_venue else None,
            extra_related_urls=salon_extra_urls,
        )

        for ev_date, st, et in expanded:
            records.append(
                RawEventRecord(
                    source_type=SourceType.MAEBASHI_SHAKYO,
                    source_url=SHAKYO_KOSODATE_SALON_PAGE_URL,
                    raw_title=title,
                    event_date=ev_date,
                    raw_venue_name=venue_name,
                    raw_start_time=st,
                    raw_end_time=et,
                    raw_description=description,
                    raw_target_age=row.target_age,
                    raw_categories=categories,
                    requires_reservation=None,
                    address=address,
                    facility_hint_id=facility_hint_id,
                    sub_source_urls=list(sub_links),
                )
            )

    return records
