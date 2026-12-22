package jp.maebashi.kosodate.domain.usecase

import jp.maebashi.kosodate.domain.model.CalendarEventItem
import jp.maebashi.kosodate.domain.model.ChildEvent
import jp.maebashi.kosodate.domain.model.ParticipationStatus
import jp.maebashi.kosodate.domain.model.UserSettings
import jp.maebashi.kosodate.domain.repository.LocalNotificationScheduler
import kotlinx.datetime.DateTimeUnit
import kotlinx.datetime.LocalDate
import kotlinx.datetime.LocalTime
import kotlinx.datetime.minus
import kotlinx.datetime.plus

/**
 * ローカル通知として予約・発火するためのペイロードモデル
 */
data class ScheduledNotificationPayload(
    val eventId: String,
    val title: String,
    val body: String,
    val eventDate: LocalDate,
    val triggerDate: LocalDate,
    val notifyHour: Int,
    val notifyMinute: Int,
    val status: ParticipationStatus,
    val matchedChildLabels: List<String>,
)

/**
 * 前日プッシュ通知の判定・ペイロード生成・スケジューラ連携を担うユースケース
 *
 * 【最重要仕様】
 * - 通知対象は「行く (ParticipationStatus.GOING)」または「興味あり (ParticipationStatus.INTERESTED)」のみ。
 * - 「未設定 (ParticipationStatus.UNSET)」および「行かない (ParticipationStatus.NOT_GOING)」は絶対に通知しない。
 */
object NotificationPlanner {

    /**
     * 指定されたイベント・参加ステータス・ユーザー設定・現在日付（および任意で現在時刻）に基づき、
     * 前日通知を予約すべきかどうかを厳密に判定する。
     *
     * - [nowTime] が指定されており、通知予定日（開催前日）が今日と一致する場合、
     *   すでに設定時刻（`notifyHour:notifyMinute`）を過ぎていれば false を返す（過去時刻アラームの即時発火防止）。
     */
    fun shouldScheduleNotification(
        event: ChildEvent,
        status: ParticipationStatus,
        settings: UserSettings,
        today: LocalDate,
        nowTime: LocalTime? = null,
    ): Boolean {
        // 1. プッシュ通知設定がOFFなら通知しない
        if (!settings.pushEnabled) return false

        // 2. 中止イベントは通知しない
        if (event.isCancelled) return false

        // 3. 【最重要】「行く (GOING)」「興味あり (INTERESTED)」のみ通知対象
        //    「未設定 (UNSET)」「行かない (NOT_GOING)」は絶対に通知しない
        val isEligibleStatus = when (status) {
            ParticipationStatus.GOING,
            ParticipationStatus.INTERESTED -> true
            ParticipationStatus.UNSET,
            ParticipationStatus.NOT_GOING -> false
        }
        if (!isEligibleStatus) return false

        // 4. 開催日が今日以前（過去または当日）の場合は前日通知タイミングを過ぎているため対象外
        if (event.eventDate <= today) return false

        // 5. 前日通知日（開催日 - 1日）が今日の場合、すでに通知設定時刻を過ぎていれば予約しない
        val triggerDate = event.eventDate.minus(1, DateTimeUnit.DAY)
        if (nowTime != null && triggerDate == today) {
            val notifyTime = LocalTime(
                hour = settings.notifyHour.coerceIn(0, 23),
                minute = settings.notifyMinute.coerceIn(0, 59),
            )
            if (notifyTime <= nowTime) return false
        }

        return true
    }

    /**
     * 単一イベントの前日通知ペイロードを生成する
     */
    fun createPayload(
        event: ChildEvent,
        status: ParticipationStatus,
        matchedChildLabels: List<String>,
        settings: UserSettings,
    ): ScheduledNotificationPayload {
        val triggerDate = event.eventDate.minus(1, DateTimeUnit.DAY)
        val statusBadge = when (status) {
            ParticipationStatus.GOING -> "行く予定"
            ParticipationStatus.INTERESTED -> "興味あり"
            else -> status.displayName
        }
        val title = "【明日開催・$statusBadge】${event.title}"

        val timeText = formatTimeRange(event.startTime, event.endTime)
        val childText = if (matchedChildLabels.isNotEmpty()) {
            " / 対象: ${matchedChildLabels.joinToString("・")}"
        } else {
            ""
        }
        val reservationText = if (event.requiresReservation == true) "（要予約）" else ""
        val body = "明日 $timeText @ ${event.venueName}$reservationText$childText"

        return ScheduledNotificationPayload(
            eventId = event.id,
            title = title,
            body = body,
            eventDate = event.eventDate,
            triggerDate = triggerDate,
            notifyHour = settings.notifyHour,
            notifyMinute = settings.notifyMinute,
            status = status,
            matchedChildLabels = matchedChildLabels,
        )
    }

    /**
     * 明日（`tomorrow = today + 1 day`）開催のイベントのうち、通知すべきイベント一覧の通知ペイロードを生成する純粋関数。
     * - `settings.pushEnabled == false` の場合は空リストを返す
     * - `event.isCancelled == true` のイベントは除外する
     * - `ParticipationStatus.GOING` / `ParticipationStatus.INTERESTED` のみ抽出し、`UNSET` / `NOT_GOING` は除外する
     */
    fun buildTomorrowNotificationPayloads(
        events: List<CalendarEventItem>,
        settings: UserSettings,
        today: LocalDate,
    ): List<ScheduledNotificationPayload> {
        if (!settings.pushEnabled) return emptyList()

        val tomorrow = today.plus(1, DateTimeUnit.DAY)

        return events
            .asSequence()
            .filter { item -> item.event.eventDate == tomorrow }
            .filter { item ->
                shouldScheduleNotification(
                    event = item.event,
                    status = item.status,
                    settings = settings,
                    today = today,
                )
            }
            .sortedWith(
                compareBy<CalendarEventItem> { it.event.startTime ?: LocalTime(23, 59) }
                    .thenBy { it.event.id }
            )
            .map { item ->
                createPayload(
                    event = item.event,
                    status = item.status,
                    matchedChildLabels = item.matchedChildLabels,
                    settings = settings,
                )
            }
            .toList()
    }

    /**
     * 明日開催の通知対象イベント群から、1通にまとめたダイジェスト通知メッセージ本文を生成する純粋関数。
     * 対象イベントが0件の場合は null を返す。
     */
    fun buildTomorrowDigestMessage(
        events: List<CalendarEventItem>,
        settings: UserSettings,
        today: LocalDate,
    ): String? {
        val payloads = buildTomorrowNotificationPayloads(events, settings, today)
        if (payloads.isEmpty()) return null

        val header = "明日の予定（「行く」「興味あり」）が${payloads.size}件あります。"
        val lines = payloads.map { payload ->
            "・${payload.title.removePrefix("【明日開催・行く予定】").removePrefix("【明日開催・興味あり】")}（${payload.status.displayName}）: ${payload.body}"
        }
        return (listOf(header) + lines).joinToString("\n")
    }

    /**
     * 単一イベントのステータス更新時に、ローカル通知を予約またはキャンセルする。
     */
    fun syncSingleEventNotification(
        scheduler: LocalNotificationScheduler,
        event: ChildEvent,
        status: ParticipationStatus,
        matchedChildLabels: List<String>,
        settings: UserSettings,
        today: LocalDate,
        nowTime: LocalTime? = null,
    ) {
        if (shouldScheduleNotification(
                event = event,
                status = status,
                settings = settings,
                today = today,
                nowTime = nowTime,
            )
        ) {
            scheduler.scheduleDayBeforeNotification(
                event = event,
                status = status,
                matchedChildLabels = matchedChildLabels,
                notifyHour = settings.notifyHour,
                notifyMinute = settings.notifyMinute,
                today = today,
            )
        } else {
            scheduler.cancelNotification(event.id)
        }
    }

    /**
     * 設定変更時（`pushEnabled` 切り替えや通知時刻変更など）に全イベントの通知予約を再同期する。
     */
    fun syncAllNotifications(
        scheduler: LocalNotificationScheduler,
        events: List<ChildEvent>,
        statuses: Map<String, ParticipationStatus>,
        matchedLabelsByEventId: Map<String, List<String>>,
        settings: UserSettings,
        today: LocalDate,
        nowTime: LocalTime? = null,
    ) {
        if (!settings.pushEnabled) {
            scheduler.cancelAllNotifications()
            return
        }

        events.forEach { event ->
            val status = statuses[event.id] ?: ParticipationStatus.UNSET
            val matchedLabels = matchedLabelsByEventId[event.id].orEmpty()
            syncSingleEventNotification(
                scheduler = scheduler,
                event = event,
                status = status,
                matchedChildLabels = matchedLabels,
                settings = settings,
                today = today,
                nowTime = nowTime,
            )
        }
    }

    private fun formatTimeRange(startTime: LocalTime?, endTime: LocalTime?): String {
        if (startTime == null) return "時間未定"
        val startStr = formatTime(startTime)
        return if (endTime != null) {
            "$startStr〜${formatTime(endTime)}"
        } else {
            "$startStr〜"
        }
    }

    private fun formatTime(time: LocalTime): String {
        val h = time.hour.toString().padStart(2, '0')
        val m = time.minute.toString().padStart(2, '0')
        return "$h:$m"
    }
}

/**
 * トップレベル関数エイリアス（直接インポート用）
 */
fun buildTomorrowNotificationPayloads(
    events: List<CalendarEventItem>,
    settings: UserSettings,
    today: LocalDate,
): List<ScheduledNotificationPayload> =
    NotificationPlanner.buildTomorrowNotificationPayloads(events, settings, today)
