package jp.maebashi.kosodate

import jp.maebashi.kosodate.domain.model.ChildEvent
import jp.maebashi.kosodate.domain.model.ParticipationStatus
import jp.maebashi.kosodate.domain.repository.LocalNotificationScheduler
import kotlinx.datetime.LocalDate

/**
 * テスト用のモックローカル通知スケジューラ
 */
internal class RecordingNotificationScheduler : LocalNotificationScheduler {
    data class ScheduledCall(
        val event: ChildEvent,
        val status: ParticipationStatus,
        val matchedChildLabels: List<String>,
        val notifyHour: Int,
        val notifyMinute: Int,
        val today: LocalDate,
    )

    val activeNotifications = mutableMapOf<String, ScheduledCall>()
    val scheduleHistory = mutableListOf<ScheduledCall>()
    val cancelledEventIds = mutableListOf<String>()
    var cancelAllCallCount: Int = 0

    override fun scheduleDayBeforeNotification(
        event: ChildEvent,
        status: ParticipationStatus,
        matchedChildLabels: List<String>,
        notifyHour: Int,
        notifyMinute: Int,
        today: LocalDate,
    ) {
        val call = ScheduledCall(
            event = event,
            status = status,
            matchedChildLabels = matchedChildLabels,
            notifyHour = notifyHour,
            notifyMinute = notifyMinute,
            today = today,
        )
        activeNotifications[event.id] = call
        scheduleHistory.add(call)
    }

    override fun cancelNotification(eventId: String) {
        activeNotifications.remove(eventId)
        cancelledEventIds.add(eventId)
    }

    override fun cancelAllNotifications() {
        activeNotifications.clear()
        cancelAllCallCount += 1
    }
}
