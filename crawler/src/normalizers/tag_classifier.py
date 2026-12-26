"""
イベントタイトル・説明文・元カテゴリから5つの標準タグ（動く・作る・聴く・見る・話す）へ分類するモジュール
"""
from __future__ import annotations

from typing import Optional
import unicodedata

from ..models import EventTag


# 各タグのキーワード定義（長い・具体的なキーワードから順に定義）
_TAG_KEYWORDS: dict[EventTag, tuple[str, ...]] = {
    EventTag.MOVE: (
        "ベビーマッサージ",
        "ベビマ",
        "バランスボール",
        "園庭開放",
        "校庭開放",
        "ホール開放",
        "体育室開放",
        "水遊び",
        "みずあそび",
        "プール",
        "外遊び",
        "そとあそび",
        "お散歩",
        "散歩",
        "鬼ごっこ",
        "体操",
        "たいそう",
        "ヨガ",
        "ストレッチ",
        "ダンス",
        "運動",
        "スポーツ",
        "かけっこ",
        "トランポリン",
        "ボール遊び",
        "ボールあそび",
        "からだあそび",
        "体遊び",
        "体あそび",
        "ハイハイレース",
        "よちよちレース",
        "エアロビ",
        "ピラティス",
        "エクササイズ",
        "ママビクス",
        "体力増進",
    ),
    EventTag.MAKE: (
        "手形アート",
        "足形アート",
        "手形足形",
        "手形・足形",
        "手形スタンプ",
        "足形スタンプ",
        "離乳食づくり",
        "離乳食作り",
        "お菓子づくり",
        "お菓子作り",
        "おもちゃ作り",
        "おもちゃづくり",
        "ワークショップ",
        "クッキング",
        "お絵かき",
        "おえかき",
        "ぬりえ",
        "塗り絵",
        "折り紙",
        "おりがみ",
        "工作",
        "こうさく",
        "制作",
        "製作",
        "せいさく",
        "クラフト",
        "ハンドメイド",
        "手作り",
        "手づくり",
        "料理",
        "調理",
        "DIY",
        "スクラップブッキング",
        "ロゼット",
        "スライム",
        "作り",
        "作ろう",
        "手型",
        "足形DEアート",
        "書道",
        "書初め",
    ),
    EventTag.LISTEN: (
        "リトミック",
        "おはなし会",
        "お話会",
        "お話し会",
        "おはなしひろば",
        "おはなしの会",
        "読み聞かせ",
        "よみきかせ",
        "わらべうた",
        "おとあそび",
        "音あそび",
        "音遊び",
        "コンサート",
        "紙芝居",
        "かみしばい",
        "大型絵本",
        "絵本",
        "えほん",
        "音楽",
        "楽器",
        "ピアノ",
        "ハンドベル",
        "吹奏楽",
        "オーケストラ",
        "合唱",
        "童謡",
        "うた",
        "歌",
    ),
    EventTag.WATCH: (
        "プラネタリウム",
        "パネルシアター",
        "ペープサート",
        "エプロンシアター",
        "ブラックシアター",
        "シルエットシアター",
        "マジックショー",
        "サイエンスショー",
        "人形劇",
        "影絵劇",
        "影絵",
        "上映会",
        "映画会",
        "映画",
        "観劇",
        "演劇",
        "ミュージカル",
        "マジック",
        "手品",
        "大道芸",
        "バルーンアートショー",
        "ショー",
        "展示",
        "展覧会",
        "星空観望",
        "天体観望",
    ),
    EventTag.TALK: (
        "子育てサロン",
        "おしゃべり会",
        "おしゃべりサロン",
        "おしゃべり",
        "座談会",
        "茶話会",
        "交流会",
        "親子のつどい",
        "お誕生会",
        "誕生会",
        "誕生日会",
        "バースデー",
        "身体測定",
        "発育測定",
        "身長体重",
        "育児相談",
        "子育て相談",
        "栄養相談",
        "歯科相談",
        "母乳相談",
        "発達相談",
        "相談会",
        "マタニティ",
        "プレママ",
        "妊婦",
        "フリーマーケット",
        "フリマ",
        "マルシェ",
        "おゆずり会",
        "お譲り会",
        "交換会",
        "サロン",
        "交流",
        "ひろば",
        "広場",
        "カフェ",
        "講習",
        "講座",
    ),
}

# igoo等の外部メディアカテゴリ名から標準5タグへのマッピング
_RAW_CATEGORY_MAPPING: dict[str, EventTag] = {
    "動かす": EventTag.MOVE,
    "遊ぶ": EventTag.MOVE,
    "運動": EventTag.MOVE,
    "スポーツ": EventTag.MOVE,
    "作る": EventTag.MAKE,
    "工作": EventTag.MAKE,
    "体験": EventTag.MAKE,
    "ワークショップ": EventTag.MAKE,
    "聴く": EventTag.LISTEN,
    "音楽": EventTag.LISTEN,
    "読み聞かせ": EventTag.LISTEN,
    "観る": EventTag.WATCH,
    "見る": EventTag.WATCH,
    "映画": EventTag.WATCH,
    "プラネタリウム": EventTag.WATCH,
    "くつろぐ": EventTag.TALK,
    "考える": EventTag.TALK,
    "食べる": EventTag.TALK,
    "話す": EventTag.TALK,
    "相談": EventTag.TALK,
    "交流": EventTag.TALK,
    "サロン": EventTag.TALK,
}

# 同点時の優先順序
_TAG_PRIORITY_ORDER: tuple[EventTag, ...] = (
    EventTag.MOVE,
    EventTag.MAKE,
    EventTag.LISTEN,
    EventTag.WATCH,
    EventTag.TALK,
)


def classify_tags(
    title: str,
    description: str = "",
    raw_categories: Optional[list[str]] = None,
) -> list[EventTag]:
    """
    イベントのタイトル・説明文・元カテゴリから最低1つ〜最大3つの EventTag を優先度順・重複なしで返す。
    """
    norm_title = unicodedata.normalize("NFKC", title or "").lower()
    norm_desc = unicodedata.normalize("NFKC", description or "").lower()
    categories = raw_categories or []

    scores: dict[EventTag, int] = {tag: 0 for tag in _TAG_PRIORITY_ORDER}

    # 1. タイトル内のキーワード一致（高ウェイト: +10点 / キーワード）
    for tag, keywords in _TAG_KEYWORDS.items():
        for kw in keywords:
            norm_kw = unicodedata.normalize("NFKC", kw).lower()
            if norm_kw in norm_title:
                scores[tag] += 10

    # 2. 元カテゴリ（igoo等）の一致（中ウェイト: +6点）
    for cat in categories:
        norm_cat = unicodedata.normalize("NFKC", cat).strip()
        if not norm_cat:
            continue
        # 完全一致または部分一致
        if norm_cat in _RAW_CATEGORY_MAPPING:
            scores[_RAW_CATEGORY_MAPPING[norm_cat]] += 6
        else:
            for key, mapped_tag in _RAW_CATEGORY_MAPPING.items():
                if key in norm_cat:
                    scores[mapped_tag] += 5

    # 3. 説明文内のキーワード一致（補助ウェイト: +3点 / キーワード）
    if norm_desc:
        for tag, keywords in _TAG_KEYWORDS.items():
            for kw in keywords:
                norm_kw = unicodedata.normalize("NFKC", kw).lower()
                if norm_kw in norm_desc:
                    scores[tag] += 3

    # スコアが正のタグをスコア降順（同点なら _TAG_PRIORITY_ORDER 順）でソート
    matched_tags = [
        tag
        for tag in sorted(
            _TAG_PRIORITY_ORDER,
            key=lambda t: (-scores[t], _TAG_PRIORITY_ORDER.index(t)),
        )
        if scores[tag] > 0
    ]

    if not matched_tags:
        # どのキーワードにも該当しない場合のデフォルトフォールバック
        return [EventTag.TALK]

    return matched_tags[:3]
