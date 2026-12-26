package jp.maebashi.kosodate.ui.viewmodel

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import jp.maebashi.kosodate.domain.model.CalendarEventItem
import jp.maebashi.kosodate.domain.model.ChildProfile
import jp.maebashi.kosodate.domain.model.EventDataSourceMode
import jp.maebashi.kosodate.domain.model.EventSyncState
import jp.maebashi.kosodate.domain.model.EventTag
import jp.maebashi.kosodate.domain.model.ParticipationStatus
import jp.maebashi.kosodate.domain.model.UserSettings
import jp.maebashi.kosodate.domain.repository.ExternalUrlLauncher
import jp.maebashi.kosodate.domain.repository.KosodateRepository
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.flatMapLatest
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.datetime.Clock
import kotlinx.datetime.DatePeriod
import kotlinx.datetime.LocalDate
import kotlinx.datetime.TimeZone
import kotlinx.datetime.minus
import kotlinx.datetime.plus
import kotlinx.datetime.todayIn

/**
 * カレンダー画面・設定画面で共有するUI状態
 */
data class KosodateUiState(
    val today: LocalDate,
    val currentYear: Int,
    val currentMonth: Int,
    val selectedDate: LocalDate,
    val selectedTag: EventTag? = null,
    val children: List<ChildProfile> = emptyList(),
    val settings: UserSettings = UserSettings(),
    val monthlyEvents: List<CalendarEventItem> = emptyList(),
    val selectedEventForSheet: CalendarEventItem? = null,
    val validationMessage: String? = null,
    val syncState: EventSyncState = EventSyncState.Idle,
    val isDebugMenuAvailable: Boolean = false,
    val dataSourceMode: EventDataSourceMode = EventDataSourceMode.PRODUCTION,
) {
    val isLoading: Boolean
        get() = syncState is EventSyncState.Loading

    val loadErrorMessage: String?
        get() = (syncState as? EventSyncState.Error)?.message

    val staleCacheWarningMessage: String?
        get() = (syncState as? EventSyncState.StaleCacheWarning)?.let { warning ->
            if (!warning.lastUpdatedDisplayText.isNullOrBlank()) {
                "データ更新に失敗しました。情報が古い可能性があります。更新日時: ${warning.lastUpdatedDisplayText}"
            } else {
                "データ更新に失敗しました。情報が古い可能性があります。"
            }
        }
    /**
     * 日付ごとの対象イベント一覧マップ（カレンダーグリッドの件数・ドット表示用）
     */
    val eventsByDate: Map<LocalDate, List<CalendarEventItem>>
        get() = monthlyEvents.groupBy { it.event.eventDate }

    /**
     * 現在選択中の日付のイベント一覧（開始時刻順）
     */
    val selectedDateEvents: List<CalendarEventItem>
        get() = eventsByDate[selectedDate]
            ?.sortedWith(compareBy({ it.event.startTime }, { it.event.title }))
            .orEmpty()

    /**
     * 新規で子どもを追加する際の初期提案ラベル（「第一子」「第二子」…）
     */
    val suggestedNextChildLabel: String
        get() = ChildProfile.defaultLabelForOrder(children.size + 1)

    /**
     * カレンダー閲覧可能範囲の開始月（当月1日）
     */
    val minMonthStart: LocalDate
        get() = KosodateViewModel.minMonthStartFor(today)

    /**
     * カレンダー閲覧可能範囲の終了月（2ヶ月先の1日）
     */
    val maxMonthStart: LocalDate
        get() = KosodateViewModel.maxMonthStartFor(today)

    /**
     * カレンダーでスワイプ可能な総月数（当月〜2ヶ月先の計3ヶ月）
     */
    val totalDisplayMonths: Int
        get() = KosodateViewModel.TOTAL_DISPLAY_MONTHS
}

private data class CalendarFilterControlState(
    val today: LocalDate,
    val currentYear: Int,
    val currentMonth: Int,
    val selectedDate: LocalDate,
    val selectedTag: EventTag? = null,
    val selectedEventIdForSheet: String? = null,
    val validationMessage: String? = null,
)

@OptIn(ExperimentalCoroutinesApi::class)
class KosodateViewModel(
    private val repository: KosodateRepository,
    private val urlLauncher: ExternalUrlLauncher,
    private val todayProvider: () -> LocalDate = {
        Clock.System.todayIn(TimeZone.of("Asia/Tokyo"))
    },
) : ViewModel() {

    private val initialToday: LocalDate = todayProvider()

    private val controlState = MutableStateFlow(
        CalendarFilterControlState(
            today = initialToday,
            currentYear = initialToday.year,
            currentMonth = initialToday.monthNumber,
            selectedDate = initialToday,
            selectedTag = null,
            selectedEventIdForSheet = null,
            validationMessage = null,
        )
    )

    private val pendingNotificationEventId = MutableStateFlow<String?>(null)

    init {
        refreshEvents()
        viewModelScope.launch {
            combine(
                pendingNotificationEventId,
                repository.allEventsFlow,
            ) { eventId, allEvents ->
                eventId to allEvents
            }.collect { (eventId, allEvents) ->
                if (eventId.isNullOrBlank()) return@collect
                val target = allEvents.firstOrNull { it.id == eventId } ?: return@collect
                controlState.update { current ->
                    val targetMonthStart = LocalDate(target.eventDate.year, target.eventDate.monthNumber, 1)
                    val clampedMonth = clampMonthStart(targetMonthStart, current.today)
                    if (clampedMonth != targetMonthStart) {
                        current
                    } else {
                        current.copy(
                            currentYear = target.eventDate.year,
                            currentMonth = target.eventDate.monthNumber,
                            selectedDate = target.eventDate,
                            selectedTag = null,
                            selectedEventIdForSheet = target.id,
                        )
                    }
                }
                pendingNotificationEventId.value = null
            }
        }
    }

    private val monthlyEventsFlow = controlState.flatMapLatest { control ->
        repository.observeFilteredEvents(
            year = control.currentYear,
            month = control.currentMonth,
            selectedTag = control.selectedTag,
        )
    }

    private val syncAndDebugFlow = combine(
        repository.syncStateFlow,
        repository.dataSourceModeFlow,
    ) { syncState, dataSourceMode ->
        syncState to dataSourceMode
    }

    val uiState: StateFlow<KosodateUiState> = combine(
        controlState,
        repository.childrenFlow,
        repository.settingsFlow,
        monthlyEventsFlow,
        syncAndDebugFlow,
    ) { control, children, settings, monthlyEvents, (syncState, dataSourceMode) ->
        val sheetEvent = control.selectedEventIdForSheet?.let { targetId ->
            monthlyEvents.firstOrNull { it.event.id == targetId }
        }
        KosodateUiState(
            today = control.today,
            currentYear = control.currentYear,
            currentMonth = control.currentMonth,
            selectedDate = control.selectedDate,
            selectedTag = control.selectedTag,
            children = children.sortedBy { it.sortOrder },
            settings = settings,
            monthlyEvents = monthlyEvents,
            selectedEventForSheet = sheetEvent,
            validationMessage = control.validationMessage,
            syncState = syncState,
            isDebugMenuAvailable = repository.isDebugMenuAvailable,
            dataSourceMode = dataSourceMode,
        )
    }.stateIn(
        scope = viewModelScope,
        started = SharingStarted.WhileSubscribed(5_000),
        initialValue = KosodateUiState(
            today = initialToday,
            currentYear = initialToday.year,
            currentMonth = initialToday.monthNumber,
            selectedDate = initialToday,
            isDebugMenuAvailable = repository.isDebugMenuAvailable,
            dataSourceMode = repository.dataSourceModeFlow.value,
        ),
    )

    /**
     * 現在のデータ取得先から最新イベントデータを強制再取得する（初回・エラー時再試行・開発者メニュー用）
     */
    fun refreshEvents() {
        viewModelScope.launch {
            repository.refreshEvents()
        }
    }

    /**
     * バックグラウンドからのフォアグラウンド復帰時に呼び出す。
     * - 日付を跨いでいた場合は「今日」表示を最新日へ同期する
     * - 前回取得から一定時間経過または定期更新時刻（JST 08:05 / 18:05）を跨いだ場合のみサイレント再取得する
     */
    fun onAppForegrounded() {
        val latestToday = todayProvider()
        controlState.update { current ->
            if (latestToday == current.today) {
                current
            } else {
                val wasOnOldToday = current.selectedDate == current.today
                val wasOnOldTodayMonth =
                    current.currentYear == current.today.year &&
                        current.currentMonth == current.today.monthNumber
                val rawMonthStart = if (wasOnOldToday && wasOnOldTodayMonth) {
                    LocalDate(latestToday.year, latestToday.monthNumber, 1)
                } else {
                    LocalDate(current.currentYear, current.currentMonth, 1)
                }
                val clampedMonthStart = clampMonthStart(rawMonthStart, latestToday)
                val nextSelectedDate = when {
                    wasOnOldToday -> latestToday
                    clampedMonthStart != rawMonthStart -> {
                        if (clampedMonthStart.year == latestToday.year &&
                            clampedMonthStart.monthNumber == latestToday.monthNumber
                        ) {
                            latestToday
                        } else {
                            clampedMonthStart
                        }
                    }
                    else -> current.selectedDate
                }
                current.copy(
                    today = latestToday,
                    currentYear = clampedMonthStart.year,
                    currentMonth = clampedMonthStart.monthNumber,
                    selectedDate = nextSelectedDate,
                )
            }
        }
        viewModelScope.launch {
            repository.refreshEventsIfStale()
        }
    }

    /**
     * Debug ビルド限定でデータ取得先（本番 / data-dev / シード）を切り替える（Release では常に無視）
     */
    fun setDataSourceMode(mode: EventDataSourceMode) {
        viewModelScope.launch {
            repository.setDataSourceMode(mode)
        }
    }

    /**
     * 指定した年月へ移動する（当月〜2ヶ月先の取得対象範囲内へクランプ）
     */
    fun selectMonth(year: Int, month: Int) {
        controlState.update { current ->
            val clamped = clampMonthStart(LocalDate(year, month, 1), current.today)
            if (current.currentYear == clamped.year && current.currentMonth == clamped.monthNumber) {
                current
            } else {
                val targetDate = if (clamped.year == current.today.year && clamped.monthNumber == current.today.monthNumber) {
                    current.today
                } else {
                    clamped
                }
                current.copy(
                    currentYear = clamped.year,
                    currentMonth = clamped.monthNumber,
                    selectedDate = targetDate,
                    selectedEventIdForSheet = null,
                )
            }
        }
    }

    /**
     * 前月へ移動する（当月より前には移動しない）
     */
    fun previousMonth() {
        controlState.update { current ->
            val firstOfCurrent = LocalDate(current.currentYear, current.currentMonth, 1)
            val prevMonthFirst = clampMonthStart(firstOfCurrent.minus(DatePeriod(months = 1)), current.today)
            if (prevMonthFirst.year == current.currentYear && prevMonthFirst.monthNumber == current.currentMonth) {
                current
            } else {
                val targetDate = if (prevMonthFirst.year == current.today.year && prevMonthFirst.monthNumber == current.today.monthNumber) {
                    current.today
                } else {
                    prevMonthFirst
                }
                current.copy(
                    currentYear = prevMonthFirst.year,
                    currentMonth = prevMonthFirst.monthNumber,
                    selectedDate = targetDate,
                    selectedEventIdForSheet = null,
                )
            }
        }
    }

    /**
     * 次月へ移動する（2ヶ月先より後には移動しない）
     */
    fun nextMonth() {
        controlState.update { current ->
            val firstOfCurrent = LocalDate(current.currentYear, current.currentMonth, 1)
            val nextMonthFirst = clampMonthStart(firstOfCurrent.plus(DatePeriod(months = 1)), current.today)
            if (nextMonthFirst.year == current.currentYear && nextMonthFirst.monthNumber == current.currentMonth) {
                current
            } else {
                current.copy(
                    currentYear = nextMonthFirst.year,
                    currentMonth = nextMonthFirst.monthNumber,
                    selectedDate = nextMonthFirst,
                    selectedEventIdForSheet = null,
                )
            }
        }
    }

    /**
     * カレンダー上の日付を選択する（対象月範囲外の日付は無視）
     */
    fun selectDate(date: LocalDate) {
        controlState.update { current ->
            val targetMonthStart = LocalDate(date.year, date.monthNumber, 1)
            val clamped = clampMonthStart(targetMonthStart, current.today)
            if (clamped != targetMonthStart) {
                current
            } else {
                current.copy(
                    currentYear = date.year,
                    currentMonth = date.monthNumber,
                    selectedDate = date,
                )
            }
        }
    }

    /**
     * 5つの単一単語タグフィルタを切り替える（同じタグを再タップ、またはnull指定で全件表示）
     */
    fun selectTag(tag: EventTag?) {
        controlState.update { current ->
            val nextTag = if (tag != null && current.selectedTag == tag) null else tag
            current.copy(selectedTag = nextTag)
        }
    }

    /**
     * イベント詳細ボトムシートを開く
     */
    fun openEventDetail(item: CalendarEventItem) {
        controlState.update { it.copy(selectedEventIdForSheet = item.event.id) }
    }

    /**
     * 通知タップ等から指定IDのイベントへ移動し、詳細ボトムシートを開く
     */
    fun openEventById(eventId: String) {
        if (eventId.isBlank()) return
        pendingNotificationEventId.value = eventId
    }

    /**
     * イベント詳細ボトムシートを閉じる
     */
    fun closeEventDetail() {
        controlState.update { it.copy(selectedEventIdForSheet = null) }
    }

    /**
     * イベントに対する「行く・興味あり・行かない」ステータスを切り替える
     * すでに同じステータスが選択されている場合は UNSET（未設定）に戻すトグル動作
     */
    fun toggleEventStatus(eventId: String, clickedStatus: ParticipationStatus) {
        val currentItem = uiState.value.monthlyEvents.firstOrNull { it.event.id == eventId }
        val currentStatus = currentItem?.status ?: ParticipationStatus.UNSET
        val newStatus = if (currentStatus == clickedStatus) {
            ParticipationStatus.UNSET
        } else {
            clickedStatus
        }
        viewModelScope.launch {
            repository.updateEventStatus(
                eventId = eventId,
                status = newStatus,
                today = controlState.value.today,
            )
        }
    }

    /**
     * 子どもの新規追加・編集保存（最大6文字バリデーション＋YYYY-MM-DD形式チェック）
     */
    fun saveChildProfile(
        existingId: String?,
        rawLabel: String,
        rawBirthDate: String,
        onSuccess: () -> Unit = {},
    ) {
        val trimmedLabel = rawLabel.trim()
        val currentChildren = uiState.value.children
        val effectiveLabel = if (trimmedLabel.isEmpty() && existingId == null) {
            ChildProfile.defaultLabelForOrder(currentChildren.size + 1)
        } else {
            trimmedLabel
        }

        if (effectiveLabel.isEmpty()) {
            controlState.update { it.copy(validationMessage = "ラベル名を1文字以上で入力してください") }
            return
        }
        if (effectiveLabel.length > ChildProfile.MAX_LABEL_LENGTH) {
            controlState.update {
                it.copy(
                    validationMessage = "ラベル名は最大${ChildProfile.MAX_LABEL_LENGTH}文字までです（現在: ${effectiveLabel.length}文字）"
                )
            }
            return
        }

        val parsedBirthDate = runCatching { LocalDate.parse(rawBirthDate.trim()) }.getOrNull()
        if (parsedBirthDate == null) {
            controlState.update {
                it.copy(validationMessage = "生年月日は YYYY-MM-DD 形式（例: 2023-05-15）で入力してください")
            }
            return
        }

        val sortOrder = existingId?.let { id ->
            currentChildren.firstOrNull { it.id == id }?.sortOrder
        } ?: (currentChildren.maxOfOrNull { it.sortOrder }?.plus(1) ?: 0)

        val childId = existingId ?: "child_${Clock.System.now().toEpochMilliseconds()}_${currentChildren.size + 1}"

        val profile = ChildProfile(
            id = childId,
            label = effectiveLabel,
            birthDate = parsedBirthDate,
            sortOrder = sortOrder,
        )

        viewModelScope.launch {
            repository.upsertChild(profile)
            controlState.update { it.copy(validationMessage = null) }
            onSuccess()
        }
    }

    /**
     * 登録済みの子どもプロフィールを削除する
     */
    fun deleteChildProfile(childId: String) {
        viewModelScope.launch {
            repository.deleteChild(childId)
        }
    }

    /**
     * バリデーションエラーメッセージをクリアする
     */
    fun clearValidationMessage() {
        controlState.update { it.copy(validationMessage = null) }
    }

    /**
     * 「対象年齢が不明確なイベントも取得・表示する」設定のON/OFF切り替え
     */
    fun setIncludeAmbiguousAge(include: Boolean) {
        val updated = uiState.value.settings.copy(includeAmbiguousAge = include)
        viewModelScope.launch {
            repository.updateSettings(updated)
        }
    }

    /**
     * 「明日のイベント通知（行く・興味ありのみ）」のON/OFF切り替え
     */
    fun setPushEnabled(enabled: Boolean) {
        val updated = uiState.value.settings.copy(pushEnabled = enabled)
        viewModelScope.launch {
            repository.updateSettings(updated)
        }
    }

    /**
     * 前日プッシュ通知の通知時刻を更新する
     */
    fun updateNotificationTime(hour: Int, minute: Int) {
        val coercedHour = hour.coerceIn(0, 23)
        val coercedMinute = minute.coerceIn(0, 59)
        val updated = uiState.value.settings.copy(
            notifyHour = coercedHour,
            notifyMinute = coercedMinute,
        )
        viewModelScope.launch {
            repository.updateSettings(updated)
        }
    }

    /**
     * 主催者URLまたはサブ媒体URLを外部ブラウザで開く
     */
    fun openEventUrl(url: String) {
        if (url.isNotBlank()) {
            urlLauncher.openUrl(url)
        }
    }

    /**
     * 会場名・住所クエリで端末のデフォルト地図アプリを開く
     */
    fun openEventMap(query: String) {
        if (query.isNotBlank()) {
            urlLauncher.openMap(query)
        }
    }

    companion object {
        /** 取得・表示対象の過去月数（0 = 当月1日から） */
        const val CALENDAR_PAST_MONTHS: Int = 0

        /** 取得・表示対象の未来月数（2 = 2ヶ月先の月末まで） */
        const val CALENDAR_FUTURE_MONTHS: Int = 2

        /** カレンダーで閲覧可能な総月数（当月〜2ヶ月先の計3ヶ月） */
        const val TOTAL_DISPLAY_MONTHS: Int = CALENDAR_PAST_MONTHS + CALENDAR_FUTURE_MONTHS + 1

        fun minMonthStartFor(today: LocalDate): LocalDate =
            LocalDate(today.year, today.monthNumber, 1)
                .minus(DatePeriod(months = CALENDAR_PAST_MONTHS))

        fun maxMonthStartFor(today: LocalDate): LocalDate =
            LocalDate(today.year, today.monthNumber, 1)
                .plus(DatePeriod(months = CALENDAR_FUTURE_MONTHS))

        fun clampMonthStart(targetMonthStart: LocalDate, today: LocalDate): LocalDate {
            val minMonth = minMonthStartFor(today)
            val maxMonth = maxMonthStartFor(today)
            return when {
                targetMonthStart < minMonth -> minMonth
                targetMonthStart > maxMonth -> maxMonth
                else -> targetMonthStart
            }
        }

        /**
         * 生年月日と基準日から「3歳4ヶ月」「0歳6ヶ月」のような年齢・月齢表記を生成する
         */
        fun formatChildAgeLabel(birthDate: LocalDate, referenceDate: LocalDate): String {
            var totalMonths = (referenceDate.year - birthDate.year) * 12 +
                (referenceDate.monthNumber - birthDate.monthNumber)
            if (referenceDate.dayOfMonth < birthDate.dayOfMonth) {
                totalMonths -= 1
            }
            val safeMonths = totalMonths.coerceAtLeast(0)
            val years = safeMonths / 12
            val months = safeMonths % 12
            return "${years}歳${months}ヶ月"
        }
    }
}
