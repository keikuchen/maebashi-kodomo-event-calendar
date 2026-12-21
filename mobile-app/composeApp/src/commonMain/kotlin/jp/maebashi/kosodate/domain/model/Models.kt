package jp.maebashi.kosodate.domain.model

import kotlinx.datetime.LocalDate
import kotlinx.datetime.LocalTime
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/**
 * ユーザー仕様で定義された5つの単一単語タグ
 */
@Serializable
enum class EventTag(val label: String) {
    @SerialName("動く") MOVE("動く"),
    @SerialName("作る") MAKE("作る"),
    @SerialName("聴く") LISTEN("聴く"),
    @SerialName("見る") WATCH("見る"),
    @SerialName("話す") TALK("話す");

    companion object {
        fun fromLabel(label: String): EventTag? = entries.firstOrNull { it.label == label.trim() }
    }
}

/**
 * イベントに対する参加・関心ステータス
 *
 * 【重要仕様】
 * 前日プッシュ通知（ローカル通知）の対象となるのは [GOING]（行く）と [INTERESTED]（興味あり）のみ。
 * [UNSET]（未設定）および [NOT_GOING]（行かない）は絶対に通知しない。
 */
@Serializable
enum class ParticipationStatus(val displayName: String) {
    UNSET("未設定"),
    GOING("行く"),
    INTERESTED("興味あり"),
    NOT_GOING("行かない");

    val shouldNotifyDayBefore: Boolean
        get() = this == GOING || this == INTERESTED
}

/**
 * 子どものプロフィール情報
 * - 性別情報は不要
 * - ラベル名は最大6文字（デフォルトは登録順に「第一子」「第二子」「第三子」…）
 */
@Serializable
data class ChildProfile(
    val id: String,
    val label: String,
    val birthDate: LocalDate,
    val sortOrder: Int = 0,
) {
    init {
        val trimmed = label.trim()
        require(trimmed.isNotEmpty()) { "子どものラベル名は1文字以上で入力してください" }
        require(trimmed.length <= MAX_LABEL_LENGTH) {
            "子どものラベル名は最大${MAX_LABEL_LENGTH}文字までです（現在: ${trimmed.length}文字）"
        }
    }

    companion object {
        const val MAX_LABEL_LENGTH = 6

        private val KANJI_NUMBERS = mapOf(
            1 to "第一子",
            2 to "第二子",
            3 to "第三子",
            4 to "第四子",
            5 to "第五子",
            6 to "第六子",
            7 to "第七子",
            8 to "第八子",
            9 to "第九子",
            10 to "第十子",
        )

        /**
         * 登録順（1始まり）に応じたデフォルトラベル（「第一子」「第二子」…）を生成する
         */
        fun defaultLabelForOrder(oneBasedOrder: Int): String {
            require(oneBasedOrder >= 1) { "oneBasedOrder must be >= 1" }
            return (KANJI_NUMBERS[oneBasedOrder] ?: "第${oneBasedOrder}子").take(MAX_LABEL_LENGTH)
        }
    }
}

/**
 * ユーザーのアプリ設定
 * - [includeAmbiguousAge]: 対象年齢が不明確なイベントを取得・表示するか
 * - [pushEnabled]: 明日のイベント（「行く・興味あり」のみ）のプッシュ通知を送るか
 */
@Serializable
data class UserSettings(
    val includeAmbiguousAge: Boolean = true,
    val pushEnabled: Boolean = true,
    val notifyHour: Int = 19,
    val notifyMinute: Int = 0,
)

/**
 * クローラー・名寄せパイプラインから配信される正規化済み子育てイベント
 */
@Serializable
data class ChildEvent(
    val id: String,
    val facilityId: String? = null,
    val dedupKey: String,
    val title: String,
    val summary: String = "",
    val eventDate: LocalDate,
    val startTime: LocalTime? = null,
    val endTime: LocalTime? = null,
    val venueName: String,
    val address: String? = null,
    val minAgeMonths: Int? = null,
    val maxAgeMonths: Int? = null,
    val isAgeAmbiguous: Boolean = false,
    val targetAgeRawText: String = "",
    val requiresReservation: Boolean? = null,
    val tags: List<EventTag>,
    val primarySourceUrl: String,
    val subSourceUrls: List<String> = emptyList(),
    val isCancelled: Boolean = false,
)

/**
 * カレンダーUI表示用に、ユーザーの参加ステータスと対象子どもラベルを合成したモデル
 */
data class CalendarEventItem(
    val event: ChildEvent,
    val status: ParticipationStatus,
    val matchedChildLabels: List<String>,
)

/**
 * 実イベントデータのネットワーク同期状態
 */
sealed interface EventSyncState {
    data object Idle : EventSyncState
    data object Loading : EventSyncState
    data class Loaded(val generatedAt: String? = null) : EventSyncState

    /**
     * ローカルキャッシュに表示対象期間（当月〜3ヶ月先）のイベントが1件以上ある状態で最新取得に失敗した場合（黄バナー）
     * @param lastUpdatedDisplayText `yyyy/MM/dd HH:mm` 形式の最終更新日時（JST 24時間表記）
     */
    data class StaleCacheWarning(
        val lastUpdatedDisplayText: String?,
    ) : EventSyncState

    /**
     * 表示対象期間内のイベントが0件の状態で取得に失敗した場合（赤バナー）
     */
    data class Error(val message: String) : EventSyncState
}

/**
 * イベントデータの取得先モード（Release ビルドでは常に [PRODUCTION] 固定）
 */
enum class EventDataSourceMode {
    /** 本番配信データ（`data` ブランチ） */
    PRODUCTION,
    /** 開発・検証データ（`data-dev` ブランチ、Debug限定） */
    DEV_BRANCH,
    /** テスト用シードデータ（Debug限定） */
    SEED,
}
