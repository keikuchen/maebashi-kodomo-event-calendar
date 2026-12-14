package jp.maebashi.kosodate.data

import jp.maebashi.kosodate.domain.model.CalendarEventItem
import jp.maebashi.kosodate.domain.model.ChildEvent
import jp.maebashi.kosodate.domain.model.ChildProfile
import jp.maebashi.kosodate.domain.model.EventTag
import jp.maebashi.kosodate.domain.model.ParticipationStatus
import jp.maebashi.kosodate.domain.model.UserSettings
import jp.maebashi.kosodate.domain.repository.KosodateRepository
import jp.maebashi.kosodate.domain.repository.LocalNotificationScheduler
import jp.maebashi.kosodate.domain.usecase.AgeFilterEngine
import jp.maebashi.kosodate.domain.usecase.NotificationPlanner
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.update
import kotlinx.datetime.LocalDate
import kotlinx.datetime.LocalTime

/**
 * デフォルトのNo-op通知スケジューラ（テストやプレビュー用フォールバック）
 */
object NoOpNotificationScheduler : LocalNotificationScheduler {
    override fun scheduleDayBeforeNotification(
        event: ChildEvent,
        status: ParticipationStatus,
        matchedChildLabels: List<String>,
        notifyHour: Int,
        notifyMinute: Int,
        today: LocalDate,
    ) = Unit

    override fun cancelNotification(eventId: String) = Unit

    override fun cancelAllNotifications() = Unit
}

/**
 * [KosodateRepository] のインメモリ・リアクティブ実装クラス。
 * - [StateFlow] ベースで子どもプロフィール・ユーザー設定・イベント参加ステータス・イベント一覧を管理
 * - [AgeFilterEngine] による開催日時点の月齢フィルタリングと対象年齢不明確イベント制御
 * - [NotificationPlanner] および [LocalNotificationScheduler] と連動し、
 *   「行く (GOING)」「興味あり (INTERESTED)」のみ前日通知をスケジュールし、
 *   「未設定 (UNSET)」「行かない (NOT_GOING)」は確実にキャンセルする。
 */
class KosodateRepositoryImpl(
    private val notificationScheduler: LocalNotificationScheduler = NoOpNotificationScheduler,
    initialEvents: List<ChildEvent> = MaebashiSeedDataSource.getSeedEvents(MaebashiSeedDataSource.DEFAULT_REFERENCE_DATE),
    initialChildren: List<ChildProfile> = MaebashiSeedDataSource.getDefaultChildren(MaebashiSeedDataSource.DEFAULT_REFERENCE_DATE),
    initialSettings: UserSettings = UserSettings(),
    initialStatuses: Map<String, ParticipationStatus> = emptyMap(),
    private val todayProvider: () -> LocalDate = {
        MaebashiSeedDataSource.DEFAULT_REFERENCE_DATE
    },
) : KosodateRepository {

    private val _childrenFlow = MutableStateFlow(
        initialChildren.sortedWith(compareBy<ChildProfile> { it.sortOrder }.thenBy { it.id })
    )
    override val childrenFlow: StateFlow<List<ChildProfile>> = _childrenFlow.asStateFlow()

    private val _settingsFlow = MutableStateFlow(initialSettings)
    override val settingsFlow: StateFlow<UserSettings> = _settingsFlow.asStateFlow()

    private val _statusesFlow = MutableStateFlow(initialStatuses)
    override val statusesFlow: StateFlow<Map<String, ParticipationStatus>> = _statusesFlow.asStateFlow()

    private val _allEventsFlow = MutableStateFlow(initialEvents)
    override val allEventsFlow: StateFlow<List<ChildEvent>> = _allEventsFlow.asStateFlow()

    override fun observeFilteredEvents(
        year: Int,
        month: Int,
        selectedTag: EventTag?,
    ): Flow<List<CalendarEventItem>> {
        return combine(
            _allEventsFlow,
            _childrenFlow,
            _settingsFlow,
            _statusesFlow,
        ) { events, children, settings, statuses ->
            val sortedChildren = children.sortedWith(
                compareBy<ChildProfile> { it.sortOrder }.thenBy { it.id }
            )

            events
                .asSequence()
                .filter { event -> !event.isCancelled }
                .filter { event ->
                    event.eventDate.year == year && event.eventDate.monthNumber == month
                }
                .filter { event ->
                    selectedTag == null || event.tags.contains(selectedTag)
                }
                .mapNotNull { event ->
                    val (shouldShow, matchedLabels) = AgeFilterEngine.evaluateEventForChildren(
                        event = event,
                        children = sortedChildren,
                        includeAmbiguousAge = settings.includeAmbiguousAge,
                    )
                    if (!shouldShow) {
                        null
                    } else {
                        CalendarEventItem(
                            event = event,
                            status = statuses[event.id] ?: ParticipationStatus.UNSET,
                            matchedChildLabels = matchedLabels,
                        )
                    }
                }
                .sortedWith(
                    compareBy<CalendarEventItem> { it.event.eventDate }
                        .thenBy { it.event.startTime ?: LocalTime(23, 59) }
                        .thenBy { it.event.id }
                )
                .toList()
        }
    }

    override suspend fun upsertChild(child: ChildProfile) {
        val trimmedLabel = child.label.trim()
        require(trimmedLabel.isNotEmpty()) { "子どものラベル名は1文字以上で入力してください" }
        require(trimmedLabel.length <= ChildProfile.MAX_LABEL_LENGTH) {
            "子どものラベル名は最大${ChildProfile.MAX_LABEL_LENGTH}文字までです（現在: ${trimmedLabel.length}文字）"
        }

        val normalizedChild = child.copy(label = trimmedLabel)
        _childrenFlow.update { currentList ->
            val existingIndex = currentList.indexOfFirst { it.id == normalizedChild.id }
            val updated = if (existingIndex >= 0) {
                currentList.toMutableList().apply {
                    this[existingIndex] = normalizedChild
                }
            } else {
                currentList + normalizedChild
            }
            updated
                .sortedWith(compareBy<ChildProfile> { it.sortOrder }.thenBy { it.id })
                .mapIndexed { idx, item -> item.copy(sortOrder = idx) }
        }

        resyncActiveNotifications(today = todayProvider())
    }

    override suspend fun deleteChild(childId: String) {
        _childrenFlow.update { currentList ->
            currentList
                .filterNot { it.id == childId }
                .sortedWith(compareBy<ChildProfile> { it.sortOrder }.thenBy { it.id })
                .mapIndexed { idx, item -> item.copy(sortOrder = idx) }
        }

        resyncActiveNotifications(today = todayProvider())
    }

    override suspend fun updateSettings(settings: UserSettings) {
        val normalizedSettings = settings.copy(
            notifyHour = settings.notifyHour.coerceIn(0, 23),
            notifyMinute = settings.notifyMinute.coerceIn(0, 59),
        )
        _settingsFlow.value = normalizedSettings

        if (!normalizedSettings.pushEnabled) {
            // プッシュ通知がOFFになった場合は全てのローカル通知予約をキャンセル
            notificationScheduler.cancelAllNotifications()
        } else {
            // プッシュ通知がONになった（または時刻等が変更された）場合は、
            // 現在 GOING / INTERESTED のイベントのみ再スケジュールし、それ以外はキャンセル
            resyncActiveNotifications(today = todayProvider())
        }
    }

    override suspend fun updateEventStatus(
        eventId: String,
        status: ParticipationStatus,
        today: LocalDate,
    ) {
        _statusesFlow.update { currentMap ->
            currentMap + (eventId to status)
        }

        val event = _allEventsFlow.value.firstOrNull { it.id == eventId }
        if (event == null) {
            notificationScheduler.cancelNotification(eventId)
            return
        }

        val currentSettings = _settingsFlow.value
        val currentChildren = _childrenFlow.value
        val (_, matchedLabels) = AgeFilterEngine.evaluateEventForChildren(
            event = event,
            children = currentChildren,
            includeAmbiguousAge = currentSettings.includeAmbiguousAge,
        )

        NotificationPlanner.syncSingleEventNotification(
            scheduler = notificationScheduler,
            event = event,
            status = status,
            matchedChildLabels = matchedLabels,
            settings = currentSettings,
            today = today,
        )
    }

    /**
     * 現在の全イベント・ステータス・子どもプロフィール・設定に基づきローカル通知を再同期する
     */
    private fun resyncActiveNotifications(today: LocalDate) {
        val settings = _settingsFlow.value
        if (!settings.pushEnabled) {
            notificationScheduler.cancelAllNotifications()
            return
        }

        val children = _childrenFlow.value
        val events = _allEventsFlow.value
        val statuses = _statusesFlow.value

        val matchedLabelsByEventId = events.associate { event ->
            val (_, labels) = AgeFilterEngine.evaluateEventForChildren(
                event = event,
                children = children,
                includeAmbiguousAge = settings.includeAmbiguousAge,
            )
            event.id to labels
        }

        NotificationPlanner.syncAllNotifications(
            scheduler = notificationScheduler,
            events = events,
            statuses = statuses,
            matchedLabelsByEventId = matchedLabelsByEventId,
            settings = settings,
            today = today,
        )
    }
}
