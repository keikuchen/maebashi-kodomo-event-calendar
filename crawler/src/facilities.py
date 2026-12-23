"""
前橋市内の主要な子育て施設マスター（表記ゆれ吸収・名寄せ用）
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional
import re
import unicodedata


@dataclass(frozen=True)
class Facility:
    id: str
    official_name: str
    aliases: tuple[str, ...] = field(default_factory=tuple)
    area: str = ""
    address: str = ""
    instagram_username: Optional[str] = None
    website_url: Optional[str] = None


MAEBASHI_FACILITIES: tuple[Facility, ...] = (
    Facility(
        id="jidoubunka",
        official_name="前橋市児童文化センター",
        aliases=("児童文化センター", "こども科学館", "前橋児童文化センター", "わくわくキッズ"),
        area="西片貝町",
        address="前橋市西片貝町五丁目8番地",
        instagram_username="maebashi_jidoubunka",
        website_url="https://www.city.maebashi.gunma.jp/soshiki/kyoiku/jidobunka/suishin/1/1/4096.html",
    ),
    Facility(
        id="genki21_hiroba",
        official_name="前橋市子育てひろば",
        aliases=("子育てひろば", "前橋プラザ元気21 子育てひろば", "元気21 3階子育てひろば", "元気21 2階子育てひろば", "親子元気ルーム", "プレイルーム（元気21）"),
        area="本町",
        address="前橋市本町二丁目12番1号 前橋プラザ元気21 2階",
        website_url="https://kosodate-hiroba.jp/",
    ),
    Facility(
        id="sukusuku_kodomokan",
        official_name="前橋すくすくこども館",
        aliases=("すくすくこども館", "群馬県生涯学習センター 少年科学館", "あすか"),
        area="文京町",
        address="前橋市文京町二丁目20番22号",
        instagram_username="maebashi_asuka",
    ),
    Facility(
        id="hiyoshi_jidoukan",
        official_name="日吉児童館",
        aliases=("前橋市日吉児童館",),
        area="日吉町",
        address="前橋市日吉町二丁目17番地10",
    ),
    Facility(
        id="asakura_jidoukan",
        official_name="朝倉児童館",
        aliases=("前橋市朝倉児童館",),
        area="朝倉町",
        address="前橋市朝倉町四丁目12番地5",
    ),
    Facility(
        id="ootomo_jidoukan",
        official_name="大友児童館",
        aliases=("前橋市大友児童館",),
        area="大友町",
        address="前橋市大友町二丁目16番地2",
    ),
    Facility(
        id="shimokoide_jidoukan",
        official_name="下小出児童館",
        aliases=("前橋市下小出児童館",),
        area="下小出町",
        address="前橋市下小出町二丁目35番地4",
    ),
    Facility(
        id="kasukawa_jidoukan",
        official_name="粕川児童館",
        aliases=("前橋市粕川児童館",),
        area="粕川町",
        address="前橋市粕川町西田面204番地2",
    ),
    Facility(
        id="fujimi_jidoukan",
        official_name="ふじみ児童館",
        aliases=("前橋市ふじみ児童館", "富士見児童館"),
        area="富士見町",
        address="前橋市富士見町田島866番地1",
    ),
    Facility(
        id="daini_hoikusho",
        official_name="前橋市立第二保育所（おやこのひろば）",
        aliases=("第二保育所", "おやこのひろば", "第二保育所子育て支援センター"),
        area="文京町",
        instagram_username="daini_oyakonohiroba",
    ),
    Facility(
        id="sogo_fukushi_kaikan",
        official_name="前橋市総合福祉会館",
        aliases=("総合福祉会館",),
        area="日吉町",
        address="前橋市日吉町二丁目17番地10",
    ),
    Facility(
        id="chuo_kominkan",
        official_name="前橋市中央公民館",
        aliases=("中央公民館", "前橋プラザ元気21 中央公民館"),
        area="本町",
        address="前橋市本町二丁目12番1号",
    ),
    Facility(
        id="chuo_event_hiroba",
        official_name="前橋中央イベント広場",
        aliases=("中央イベント広場",),
        area="千代田町",
        address="前橋市千代田町二丁目8番21号",
    ),
    Facility(
        id="maebashi_park",
        official_name="楽歩道前橋公園",
        aliases=("前橋公園", "るなぱあく", "前橋市中央児童遊園るなぱあく"),
        area="大手町",
        address="前橋市大手町三丁目16番1号",
    ),
    Facility(
        id="daisan_community",
        official_name="第三コミュニティセンター",
        aliases=("第3コミュニティセンター", "前橋市第三コミュニティセンター"),
        area="小相木町",
    ),
    Facility(
        id="kaigaya_kominkan",
        official_name="桂萱公民館",
        aliases=("前橋市桂萱公民館", "桂萱地区公民館"),
        area="上泉町",
    ),
    Facility(
        id="motosoja_service_center",
        official_name="元総社市民サービスセンター",
        aliases=("元総社公民館",),
        area="元総社町",
    ),
    Facility(
        id="oogo_ikoi",
        official_name="大胡福祉サービスセンターいこいの家",
        aliases=("いこいの家", "大胡いこいの家"),
        area="大胡町",
    ),
)


def _normalize_text(text: str) -> str:
    norm = unicodedata.normalize("NFKC", text).strip().lower()
    norm = re.sub(r"[\s　・/／()（）「」『』〜~\-－]+", "", norm)
    return norm


def resolve_facility(
    raw_venue_name: str,
    hint_id: Optional[str] = None,
    instagram_username: Optional[str] = None,
) -> Optional[Facility]:
    """会場名テキストやヒントID・Instagramアカウント名から施設マスターを特定する"""
    if hint_id:
        for fac in MAEBASHI_FACILITIES:
            if fac.id == hint_id:
                return fac

    if instagram_username:
        clean_ig = instagram_username.lstrip("@").strip().lower()
        for fac in MAEBASHI_FACILITIES:
            if fac.instagram_username and fac.instagram_username.lower() == clean_ig:
                return fac

    if not raw_venue_name:
        return None

    norm_venue = _normalize_text(raw_venue_name)
    if not norm_venue:
        return None

    # 完全一致またはエイリアス一致を優先チェック
    for fac in MAEBASHI_FACILITIES:
        candidates = (fac.official_name, *fac.aliases)
        for cand in candidates:
            norm_cand = _normalize_text(cand)
            if norm_cand and (norm_cand == norm_venue or norm_cand in norm_venue or norm_venue in norm_cand):
                return fac

    return None
