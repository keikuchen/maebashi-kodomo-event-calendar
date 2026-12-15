package jp.maebashi.kosodate.domain.repository

import jp.maebashi.kosodate.domain.model.CalendarEventItem
import jp.maebashi.kosodate.domain.model.ChildEvent
import jp.maebashi.kosodate.domain.model.ChildProfile
import jp.maebashi.kosodate.domain.model.EventDataSourceMode
import jp.maebashi.kosodate.domain.model.EventSyncState
import jp.maebashi.kosodate.domain.model.EventTag
import jp.maebashi.kosodate.domain.model.ParticipationStatus
import jp.maebashi.kosodate.domain.model.UserSettings
import kotlinx.coroutines.flow.Flow
import kotlinx.datetime.LocalDate

/**
 * アプリ内のデータアクセスを統合するリポジトリインターフェース
 */
interface KosodateRepository {
    val childrenFlow: Flow<List<ChildProfile>>
    val settingsFlow: Flow<UserSettings>
    val statusesFlow: Flow<Map<String, ParticipationStatus>>
    val allEventsFlow: Flow<List<ChildEvent>>
    val syncStateFlow: Flow<EventSyncState>

    /**
     * Debug ビルド限定の開発者メニュー（data-dev / シードデータ切替）が利用可能かどうか。
     * Release ビルドでは常に false となり、検証・シード経路は完全に遮断される。
     */
    val isDebugMenuAvailable: Boolean
    val dataSourceModeFlow: Flow<EventDataSourceMode>

    /**
     * 現在のデータ取得先から最新イベントデータを再取得する
     */
    suspend fun refreshEvents()

    /**
     * Debug ビルド限定でデータ取得先（本番 / data-dev / シード）を切り替える（Release では常に無視）
     */
    suspend fun setDataSourceMode(mode: EventDataSourceMode)

    /**
     * 子どもの年齢設定・対象年齢不明確イベントON/OFF・タグフィルタを反映したイベント一覧ストリーム
     */
    fun observeFilteredEvents(
        year: Int,
        month: Int,
        selectedTag: EventTag? = null,
    ): Flow<List<CalendarEventItem>>

    suspend fun upsertChild(child: ChildProfile)
    suspend fun deleteChild(childId: String)
    suspend fun updateSettings(settings: UserSettings)
    suspend fun updateEventStatus(
        eventId: String,
        status: ParticipationStatus,
        today: LocalDate,
    )
}

/**
 * 前日プッシュ通知（ローカル通知スケジュール）の抽象インターフェース
 * - 「行く (GOING)」「興味あり (INTERESTED)」のみ前日の指定時刻に通知をスケジュールする
 * - 「未設定 (UNSET)」「行かない (NOT_GOING)」の場合はスケジュールしない（既存予約があればキャンセルする）
 */
interface LocalNotificationScheduler {
    fun scheduleDayBeforeNotification(
        event: ChildEvent,
        status: ParticipationStatus,
        matchedChildLabels: List<String>,
        notifyHour: Int,
        notifyMinute: Int,
        today: LocalDate,
    )

    fun cancelNotification(eventId: String)

    fun cancelAllNotifications()
}

/**
 * イベント詳細から主催者ページ（前橋市HP、社協、igoo、Instagram等）をOSブラウザで開くインターフェース
 */
interface ExternalUrlLauncher {
    fun openUrl(url: String)
}
