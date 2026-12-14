package jp.maebashi.kosodate.data

import jp.maebashi.kosodate.domain.model.CalendarEventItem
import jp.maebashi.kosodate.domain.model.ChildEvent
import jp.maebashi.kosodate.domain.model.ChildProfile
import jp.maebashi.kosodate.domain.model.EventSyncState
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
import kotlinx.datetime.Clock
import kotlinx.datetime.LocalDate
import kotlinx.datetime.LocalTime
import kotlinx.datetime.TimeZone
import kotlinx.datetime.todayIn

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
 * [KosodateRepository] の実装クラス。
 * - 本番では [remoteDataSource] から最新の実イベントのみを取得し、シードデータへのフォールバックは一切行わない
 * - [StateFlow] ベースで子どもプロフィール・ユーザー設定・イベント参加ステータス・イベント一覧を管理
 * - [AgeFilterEngine] による開催日時点の月齢フィルタリングと対象年齢不明確イベント制御
 * - [NotificationPlanner] および [LocalNotificationScheduler] と連動し、
 *   「行く (GOING)」「興味あり (INTERESTED)」のみ前日通知をスケジュールする
 */
class KosodateRepositoryImpl(
    private val notificationScheduler: LocalNotificationScheduler = NoOpNotificationScheduler,
    private val remoteDataSource: EventRemoteDataSource? = null,
    private val debugSeedProvider: ((LocalDate) -> List<ChildEvent>)? = null,
    initialEvents: List<ChildEvent> = emptyList(),
    initialChildren: List<ChildProfile> = emptyList(),
    initialSettings: UserSettings = UserSettings(),
    initialStatuses: Map<String, ParticipationStatus> = emptyMap(),
    private val todayProvider: () -> LocalDate = {
        Clock.System.todayIn(TimeZone.of("Asia/Tokyo"))
    },
) : KosodateRepository {

    override val isDebugSeedModeAvailable: Boolean = debugSeedProvider != null

    private val _isUsingDebugSeedDataFlow = MutableStateFlow(false)
    override val isUsingDebugSeedDataFlow: StateFlow<Boolean> = _isUsingDebugSeedDataFlow.asStateFlow()

    private var cachedLiveEvents: List<ChildEvent> = initialEvents
    private var cachedLiveSyncState: EventSyncState =
        if (initialEvents.isNotEmpty()) EventSyncState.Loaded() else EventSyncState.Idle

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

    private val _syncStateFlow = MutableStateFlow<EventSyncState>(cachedLiveSyncState)
    override val syncStateFlow: StateFlow<EventSyncState> = _syncStateFlow.asStateFlow()

    override suspend fun refreshEvents() {
        if (_isUsingDebugSeedDataFlow.value) {
            // テスト用シードデータ表示中はシードを現在日付で再評価する
            val seedProvider = debugSeedProvider ?: return
            _allEventsFlow.value = seedProvider(todayProvider())
            _syncStateFlow.value = EventSyncState.Loaded(generatedAt = "Debug Seed")
            resyncActiveNotifications(today = todayProvider())
            return
        }

        val dataSource = remoteDataSource ?: return
        _syncStateFlow.value = EventSyncState.Loading

        dataSource.fetchEvents()
            .onSuccess { feed ->
                cachedLiveEvents = feed.events
                cachedLiveSyncState = EventSyncState.Loaded(generatedAt = feed.generatedAt)
                if (!_isUsingDebugSeedDataFlow.value) {
                    _allEventsFlow.value = feed.events
                    _syncStateFlow.value = cachedLiveSyncState
                    resyncActiveNotifications(today = todayProvider())
                }
            }
            .onFailure {
                // 【重要】取得失敗時にシードデータへフォールバックしない（嘘の情報を表示しないため）
                val errorState = EventSyncState.Error(
                    message = "イベント情報を取得できませんでした。通信環境を確認して再読み込みしてください。"
                )
                cachedLiveSyncState = errorState
                if (!_isUsingDebugSeedDataFlow.value) {
                    _syncStateFlow.value = errorState
                }
            }
    }

    override suspend fun setUseDebugSeedData(enabled: Boolean) {
        // Release ビルド（debugSeedProvider == null）では絶対にシードへ切り替えない
        val seedProvider = debugSeedProvider ?: return
        if (_isUsingDebugSeedDataFlow.value == enabled) return

        _isUsingDebugSeedDataFlow.value = enabled
        if (enabled) {
            _allEventsFlow.value = seedProvider(todayProvider())
            _syncStateFlow.value = EventSyncState.Loaded(generatedAt = "Debug Seed")
            resyncActiveNotifications(today = todayProvider())
        } else {
            _allEventsFlow.value = cachedLiveEvents
            _syncStateFlow.value = cachedLiveSyncState
            if (cachedLiveEvents.isEmpty() && remoteDataSource != null) {
                refreshEvents()
            } else {
                resyncActiveNotifications(today = todayProvider())
            }
        }
    }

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
            notificationScheduler.cancelAllNotifications()
        } else {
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
