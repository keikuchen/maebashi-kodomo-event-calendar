package jp.maebashi.kosodate.data

import jp.maebashi.kosodate.domain.model.CalendarEventItem
import jp.maebashi.kosodate.domain.model.ChildEvent
import jp.maebashi.kosodate.domain.model.ChildProfile
import jp.maebashi.kosodate.domain.model.EventDataSourceMode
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
import kotlinx.datetime.Instant
import kotlinx.datetime.LocalDate
import kotlinx.datetime.LocalTime
import kotlinx.datetime.TimeZone
import kotlinx.datetime.toLocalDateTime
import kotlinx.datetime.todayIn
import kotlin.time.Duration.Companion.hours
import kotlin.time.Duration.Companion.minutes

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
    private val devRemoteDataSource: EventRemoteDataSource? = null,
    private val debugSeedProvider: ((LocalDate) -> List<ChildEvent>)? = null,
    initialEvents: List<ChildEvent> = emptyList(),
    initialChildren: List<ChildProfile> = emptyList(),
    initialSettings: UserSettings = UserSettings(),
    initialStatuses: Map<String, ParticipationStatus> = emptyMap(),
    private val todayProvider: () -> LocalDate = {
        Clock.System.todayIn(JST_TIME_ZONE)
    },
    private val nowProvider: () -> Instant = { Clock.System.now() },
) : KosodateRepository {

    override val isDebugMenuAvailable: Boolean =
        devRemoteDataSource != null || debugSeedProvider != null

    private val _dataSourceModeFlow = MutableStateFlow(EventDataSourceMode.PRODUCTION)
    override val dataSourceModeFlow: StateFlow<EventDataSourceMode> = _dataSourceModeFlow.asStateFlow()

    private var lastSuccessFetchAt: Instant? = null
    private var inFlightMode: EventDataSourceMode? = null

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

    private val _syncStateFlow = MutableStateFlow<EventSyncState>(
        if (initialEvents.isNotEmpty()) EventSyncState.Loaded() else EventSyncState.Idle
    )
    override val syncStateFlow: StateFlow<EventSyncState> = _syncStateFlow.asStateFlow()

    override suspend fun refreshEvents() {
        performRefresh(silent = false)
    }

    override suspend fun refreshEventsIfStale() {
        val currentMode = _dataSourceModeFlow.value
        if (currentMode == EventDataSourceMode.SEED) {
            performRefresh(silent = true)
            return
        }
        if (inFlightMode == currentMode) return

        val now = nowProvider()
        val hasExistingEvents = _allEventsFlow.value.isNotEmpty()
        if (hasExistingEvents && !isFeedStale(lastSuccessFetchAt, now)) {
            return
        }
        // すでに表示中のデータがある場合は画面を消さず裏で静かに更新する
        performRefresh(silent = hasExistingEvents)
    }

    private suspend fun performRefresh(silent: Boolean) {
        val currentMode = _dataSourceModeFlow.value
        when (currentMode) {
            EventDataSourceMode.SEED -> {
                val seedProvider = debugSeedProvider ?: return
                _allEventsFlow.value = seedProvider(todayProvider())
                _syncStateFlow.value = EventSyncState.Loaded(generatedAt = "Debug Seed")
                resyncActiveNotifications(today = todayProvider())
            }
            EventDataSourceMode.PRODUCTION -> {
                val dataSource = remoteDataSource ?: return
                fetchFromRemote(
                    expectedMode = EventDataSourceMode.PRODUCTION,
                    dataSource = dataSource,
                    silent = silent,
                )
            }
            EventDataSourceMode.DEV_BRANCH -> {
                val dataSource = devRemoteDataSource ?: return
                fetchFromRemote(
                    expectedMode = EventDataSourceMode.DEV_BRANCH,
                    dataSource = dataSource,
                    silent = silent,
                )
            }
        }
    }

    private suspend fun fetchFromRemote(
        expectedMode: EventDataSourceMode,
        dataSource: EventRemoteDataSource,
        silent: Boolean,
    ) {
        if (inFlightMode == expectedMode) return
        inFlightMode = expectedMode
        if (!silent) {
            _syncStateFlow.value = EventSyncState.Loading
        }

        try {
            dataSource.fetchEvents()
                .onSuccess { feed ->
                    if (_dataSourceModeFlow.value == expectedMode) {
                        lastSuccessFetchAt = nowProvider()
                        _allEventsFlow.value = feed.events
                        _syncStateFlow.value = EventSyncState.Loaded(generatedAt = feed.generatedAt)
                        resyncActiveNotifications(today = todayProvider())
                    }
                }
                .onFailure {
                    // 【重要】
                    // - 取得失敗時にシードデータへフォールバックしない（嘘の情報を表示しないため）
                    // - すでに取得済みのデータがある場合は _allEventsFlow を消さず更新前のデータを画面に残す
                    // - lastSuccessFetchAt を更新しないため、次回のフォアグラウンド復帰時に自動で再試行される
                    if (_dataSourceModeFlow.value == expectedMode && !silent) {
                        _syncStateFlow.value = EventSyncState.Error(
                            message = "イベント情報を取得できませんでした。通信環境を確認して再読み込みしてください。"
                        )
                    }
                }
        } finally {
            if (inFlightMode == expectedMode) {
                inFlightMode = null
            }
        }
    }

    override suspend fun setDataSourceMode(mode: EventDataSourceMode) {
        // Release ビルド（devRemoteDataSource == null && debugSeedProvider == null）では絶対に本番以外へ切り替えない
        when (mode) {
            EventDataSourceMode.DEV_BRANCH -> if (devRemoteDataSource == null) return
            EventDataSourceMode.SEED -> if (debugSeedProvider == null) return
            EventDataSourceMode.PRODUCTION -> Unit
        }
        if (_dataSourceModeFlow.value == mode) return

        _dataSourceModeFlow.value = mode
        lastSuccessFetchAt = null
        // モード切替時は別ソースの古いイベントが残らないようクリアしてから取得する
        if (mode != EventDataSourceMode.SEED) {
            _allEventsFlow.value = emptyList()
        }
        refreshEvents()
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

    companion object {
        private val JST_TIME_ZONE = TimeZone.of("Asia/Tokyo")
        private val AUTO_REFRESH_INTERVAL = 1.hours
        private val MIN_SLOT_CROSS_COOLDOWN = 5.minutes
        // GitHub Actions 定期配信（JST 08:00 / 18:00）完了を見込んだ自動鮮度チェック時刻
        private val SCHEDULED_PUBLISH_SLOT_MINUTES = listOf(
            8 * 60 + 5,   // JST 08:05
            18 * 60 + 5,  // JST 18:05
        )

        /**
         * 前回取得時刻 [lastFetchedAt] から現在時刻 [now] の間に自動再取得すべきかを判定する。
         * - 未取得（null）または 1時間以上経過している場合: true
         * - 最低クールダウン（5分）以上経過し、かつ JST 08:05 / 18:05 または日付を跨いだ場合: true
         */
        internal fun isFeedStale(lastFetchedAt: Instant?, now: Instant): Boolean {
            if (lastFetchedAt == null) return true
            val elapsed = now - lastFetchedAt
            if (elapsed >= AUTO_REFRESH_INTERVAL) return true
            if (elapsed < MIN_SLOT_CROSS_COOLDOWN) return false
            return hasCrossedScheduledPublishSlot(lastFetchedAt, now)
        }

        private fun hasCrossedScheduledPublishSlot(lastFetchedAt: Instant, now: Instant): Boolean {
            val lastJst = lastFetchedAt.toLocalDateTime(JST_TIME_ZONE)
            val nowJst = now.toLocalDateTime(JST_TIME_ZONE)
            if (nowJst.date > lastJst.date) return true
            if (nowJst.date < lastJst.date) return false

            val lastMin = lastJst.hour * 60 + lastJst.minute
            val nowMin = nowJst.hour * 60 + nowJst.minute
            return SCHEDULED_PUBLISH_SLOT_MINUTES.any { slot ->
                lastMin < slot && nowMin >= slot
            }
        }
    }
}
