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
        instagram_username="maebashi_jidoubunka_",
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
        aliases=("前橋市日吉児童館", "日吉児童館（総合福祉会館内）", "日吉児童館（総合福祉館内）"),
        area="日吉町",
        address="前橋市日吉町二丁目17-10（総合福祉会館内）",
        instagram_username="maebashi_kodomo_kosodate",
    ),
    Facility(
        id="asakura_jidoukan",
        official_name="グローバルキッズパーク児童館あさくら",
        aliases=("朝倉児童館", "前橋市朝倉児童館", "児童館あさくら", "あさくら児童館"),
        area="朝倉町",
        address="前橋市朝倉町170-3",
        instagram_username="maebashi_kodomo_kosodate",
    ),
    Facility(
        id="ootomo_jidoukan",
        official_name="グローバルキッズパーク児童館おおども",
        aliases=("大友児童館", "前橋市大友児童館", "児童館おおども", "おおども児童館"),
        area="大友町",
        address="前橋市大友町一丁目8番地",
        instagram_username="maebashi_kodomo_kosodate",
    ),
    Facility(
        id="shimokoide_jidoukan",
        official_name="グローバルキッズパーク児童館しもこいで",
        aliases=("下小出児童館", "前橋市下小出児童館", "児童館しもこいで", "しもこいで児童館"),
        area="下小出町",
        address="前橋市下小出町二丁目15",
        instagram_username="maebashi_kodomo_kosodate",
    ),
    Facility(
        id="kasukawa_jidoukan",
        official_name="かすかわ児童館（げんき館）",
        aliases=(
            "粕川児童館",
            "前橋市粕川児童館",
            "かすかわ児童館",
            "かすかわ児童館・高橋建築設計事務所 げんき館",
        ),
        area="粕川町",
        address="前橋市粕川町込皆戸526",
        instagram_username="maebashi_kodomo_kosodate",
    ),
    Facility(
        id="fujimi_jidoukan",
        official_name="ふじみじどうかん",
        aliases=("ふじみ児童館", "前橋市ふじみ児童館", "富士見児童館"),
        area="富士見町",
        address="前橋市富士見町小暮814",
        website_url="https://gfjidoukan.jimdofree.com/",
    ),
    Facility(
        id="fujimi_alice_jidoukan",
        official_name="ふじみじどうかんアリス（分館）",
        aliases=("ふじみじどうかんアリス", "じどうかんアリス", "児童館アリス"),
        area="富士見町",
        address="前橋市富士見町原之郷1758",
        website_url="https://gfjidoukan.jimdofree.com/",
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
        aliases=("総合福祉会館", "K'BIXまえばし福祉会館", "まえばし福祉会館"),
        area="日吉町",
        address="前橋市日吉町二丁目17番地10",
    ),
    Facility(
        id="chuo_kominkan",
        official_name="前橋市中央公民館",
        aliases=("中央公民館", "前橋プラザ元気21 中央公民館", "ミヤケン元気21 中央公民館"),
        area="本町",
        address="前橋市本町二丁目12番1号",
    ),
    Facility(
        id="genki21",
        official_name="前橋プラザ元気21（ミヤケン元気21）",
        aliases=("ミヤケン元気21", "前橋プラザ元気21", "元気21"),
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
        id="chuo_dori_shotengai",
        official_name="前橋中央通り商店街",
        aliases=("中央通り商店街", "前橋中央通り"),
        area="千代田町",
        address="前橋市千代田町二丁目",
    ),
    Facility(
        id="konyacho_hiroba",
        official_name="紺屋町広場（馬場川通り）",
        aliases=("馬場川通り 紺屋町広場", "紺屋町広場", "馬場川通り"),
        area="千代田町",
        address="前橋市千代田町四丁目1-2",
    ),
    Facility(
        id="maebashi_cinema_house",
        official_name="前橋シネマハウス",
        aliases=("シネマハウス", "アーツ前橋 3階"),
        area="千代田町",
        address="前橋市千代田町五丁目1番16号",
    ),
    Facility(
        id="maebashi_park",
        official_name="楽歩道前橋公園",
        aliases=("前橋公園", "るなぱあく", "前橋市中央児童遊園るなぱあく"),
        area="大手町",
        address="前橋市大手町三丁目16番1号",
        instagram_username="maebashi_park",
    ),
    Facility(
        id="daiichi_community",
        official_name="第一コミュニティセンター",
        aliases=("第1コミュニティセンター", "前橋市第一コミュニティセンター"),
        area="大手町",
        address="前橋市大手町二丁目16番4号",
    ),
    Facility(
        id="daini_community",
        official_name="第二コミュニティセンター",
        aliases=("第2コミュニティセンター", "前橋市第二コミュニティセンター"),
        area="朝日町",
        address="前橋市朝日町三丁目36番17号",
    ),
    Facility(
        id="maebashi_hoken_center",
        official_name="前橋市保健センター",
        aliases=("保健センター", "前橋保健センター"),
        area="朝日町",
        address="前橋市朝日町三丁目36番17号",
    ),
    Facility(
        id="daisan_community",
        official_name="第三コミュニティセンター",
        aliases=("第3コミュニティセンター", "前橋市第三コミュニティセンター"),
        area="岩神町",
        address="前橋市岩神町三丁目1番1号",
    ),
    Facility(
        id="daiyon_community",
        official_name="第四コミュニティセンター",
        aliases=("第4コミュニティセンター", "前橋市第四コミュニティセンター"),
        area="日吉町",
        address="前橋市日吉町二丁目17番地10",
    ),
    Facility(
        id="kaigaya_kominkan",
        official_name="桂萱公民館",
        aliases=("前橋市桂萱公民館", "桂萱地区公民館", "桂萱市民サービスセンター"),
        area="上泉町",
        address="前橋市上泉町141番地3",
    ),
    Facility(
        id="motosoja_service_center",
        official_name="元総社市民サービスセンター",
        aliases=("元総社公民館", "前橋市元総社公民館"),
        area="元総社町",
        address="前橋市元総社町三丁目1番地1",
    ),
    Facility(
        id="jounan_kominkan",
        official_name="城南公民館",
        aliases=("前橋市城南公民館", "城南支所"),
        area="二之宮町",
        address="前橋市二之宮町1320番地1",
    ),
    Facility(
        id="nankitsu_kominkan",
        official_name="南橘公民館",
        aliases=("前橋市南橘公民館", "南橘市民サービスセンター"),
        area="日輪寺町",
        address="前橋市日輪寺町158",
    ),
    Facility(
        id="eimei_kominkan",
        official_name="永明公民館",
        aliases=("前橋市永明公民館", "永明市民サービスセンター"),
        area="上大島町",
        address="前橋市上大島町930番地1",
    ),
    Facility(
        id="haga_kominkan",
        official_name="芳賀公民館",
        aliases=("前橋市芳賀公民館", "芳賀市民サービスセンター"),
        area="鳥取町",
        address="前橋市鳥取町817番地",
    ),
    Facility(
        id="azuma_kominkan",
        official_name="東公民館",
        aliases=("前橋市東公民館", "東市民サービスセンター"),
        area="箱田町",
        address="前橋市箱田町543番地1",
    ),
    Facility(
        id="kamikawabuchi_kominkan",
        official_name="上川淵公民館",
        aliases=("前橋市上川淵公民館", "上川淵市民サービスセンター"),
        area="後閑町",
        address="前橋市後閑町35番地",
    ),
    Facility(
        id="shimokawabuchi_kominkan",
        official_name="下川淵公民館",
        aliases=("前橋市下川淵公民館", "下川淵市民サービスセンター"),
        area="鶴光路町",
        address="前橋市鶴光路町701番地",
    ),
    Facility(
        id="kiyosato_kominkan",
        official_name="清里公民館",
        aliases=("前橋市清里公民館", "清里市民サービスセンター"),
        area="青梨子町",
        address="前橋市青梨子町339番地1",
    ),
    Facility(
        id="soja_kominkan",
        official_name="総社公民館",
        aliases=("前橋市総社公民館", "総社市民サービスセンター"),
        area="総社町総社",
        address="前橋市総社町総社1583番地2",
    ),
    Facility(
        id="oogo_kominkan",
        official_name="大胡公民館",
        aliases=("前橋市大胡公民館", "大胡支所"),
        area="河原浜町",
        address="前橋市河原浜町480",
    ),
    Facility(
        id="miyagi_kominkan",
        official_name="宮城公民館",
        aliases=("前橋市宮城公民館", "宮城支所"),
        area="鼻毛石町",
        address="前橋市鼻毛石町1711番地8",
    ),
    Facility(
        id="kasukawa_kominkan",
        official_name="粕川公民館",
        aliases=("前橋市粕川公民館", "粕川支所"),
        area="粕川町西田面",
        address="前橋市粕川町西田面194番地4",
    ),
    Facility(
        id="fujimi_kominkan",
        official_name="富士見公民館",
        aliases=("前橋市富士見公民館", "富士見支所"),
        area="富士見町田島",
        address="前橋市富士見町田島866番地1",
    ),
    Facility(
        id="oogo_ikoi",
        official_name="大胡福祉サービスセンターいこいの家",
        aliases=("いこいの家", "大胡いこいの家"),
        area="大胡町",
    ),
)

_GENERIC_VENUE_TERMS: frozenset[str] = frozenset(
    {
        "前橋市",
        "前橋市内",
        "前橋まちなか",
        "群馬県前橋市",
        "まえばし",
    }
)


def _normalize_text(text: str) -> str:
    norm = unicodedata.normalize("NFKC", text).strip().lower()
    # カタカナ直後の半角・全角ハイフン（例: 「センタ-」「サ-ビス」）を長音符「ー」へ正規化
    norm = re.sub(r"([ァ-ヶ])[\-－]", r"\1ー", norm)
    norm = re.sub(r"[\s　・/／()（）「」『』〜~\-－'’‘\"]+", "", norm)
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
        clean_ig_base = clean_ig.rstrip("_")
        for fac in MAEBASHI_FACILITIES:
            if not fac.instagram_username:
                continue
            fac_ig = fac.instagram_username.lower()
            if fac_ig == clean_ig or fac_ig.rstrip("_") == clean_ig_base:
                return fac

    if not raw_venue_name:
        return None

    norm_venue = _normalize_text(raw_venue_name)
    if not norm_venue:
        return None

    # 1. 完全一致を最優先（例: 「前橋プラザ元気21」が子施設のエイリアスへ誤吸込されないようにする）
    for fac in MAEBASHI_FACILITIES:
        for cand in (fac.official_name, *fac.aliases):
            norm_cand = _normalize_text(cand)
            if norm_cand and norm_cand == norm_venue:
                return fac

    # 2. 入力会場名に候補名が含まれる場合、より具体的（最長一致）な施設を採用
    best_fac: Optional[Facility] = None
    best_len = 0
    for fac in MAEBASHI_FACILITIES:
        for cand in (fac.official_name, *fac.aliases):
            norm_cand = _normalize_text(cand)
            if norm_cand and norm_cand in norm_venue and len(norm_cand) > best_len:
                best_fac = fac
                best_len = len(norm_cand)
    if best_fac is not None:
        return best_fac

    # 3. 入力が候補名の部分文字列の場合（「前橋市内」等の汎用表記による誤一致は除外）
    if len(norm_venue) >= 4 and norm_venue not in _GENERIC_VENUE_TERMS:
        for fac in MAEBASHI_FACILITIES:
            for cand in (fac.official_name, *fac.aliases):
                norm_cand = _normalize_text(cand)
                if norm_cand and norm_venue in norm_cand:
                    return fac

    return None
