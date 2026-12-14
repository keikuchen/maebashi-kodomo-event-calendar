package jp.maebashi.kosodate.platform

import jp.maebashi.kosodate.domain.model.ChildEvent
import jp.maebashi.kosodate.domain.model.ParticipationStatus
import jp.maebashi.kosodate.domain.model.UserSettings
import jp.maebashi.kosodate.domain.repository.ExternalUrlLauncher
import jp.maebashi.kosodate.domain.repository.LocalNotificationScheduler
import jp.maebashi.kosodate.domain.usecase.NotificationPlanner
import kotlinx.datetime.LocalDate
import platform.Foundation.NSDateComponents
import platform.Foundation.NSURL
import platform.UIKit.UIApplication
import platform.UserNotifications.UNAuthorizationOptionAlert
import platform.UserNotifications.UNAuthorizationOptionBadge
import platform.UserNotifications.UNAuthorizationOptionSound
import platform.UserNotifications.UNCalendarNotificationTrigger
import platform.UserNotifications.UNMutableNotificationContent
import platform.UserNotifications.UNNotificationRequest
import platform.UserNotifications.UNNotificationSound
import platform.UserNotifications.UNUserNotificationCenter

/**
 * iOS向け外部ブラウザ起動実装（UIApplication.sharedApplication.openURL）
 */
class IosExternalUrlLauncher : ExternalUrlLauncher {
    override fun openUrl(url: String) {
        val trimmed = url.trim()
        if (trimmed.isEmpty()) return
        val nsUrl = NSURL.URLWithString(trimmed) ?: return
        UIApplication.sharedApplication.openURL(
            url = nsUrl,
            options = emptyMap<Any?, Any>(),
            completionHandler = null,
        )
    }
}

/**
 * iOS向け前日ローカル通知スケジューラ実装
 * - [UNUserNotificationCenter] と [UNCalendarNotificationTrigger] を利用して前日の指定時刻に予約
 * - 「行く (GOING)」「興味あり (INTERESTED)」のみ通知予約を登録
 * - 「未設定 (UNSET)」「行かない (NOT_GOING)」は確実に通知予約をキャンセル
 */
class IosLocalNotificationScheduler : LocalNotificationScheduler {

    private val center: UNUserNotificationCenter
        get() = UNUserNotificationCenter.currentNotificationCenter()

    private var authorizationRequested = false

    override fun scheduleDayBeforeNotification(
        event: ChildEvent,
        status: ParticipationStatus,
        matchedChildLabels: List<String>,
        notifyHour: Int,
        notifyMinute: Int,
        today: LocalDate,
    ) {
        val settings = UserSettings(
            pushEnabled = true,
            notifyHour = notifyHour,
            notifyMinute = notifyMinute,
        )

        // 【重要】「行く」「興味あり」以外（未設定・行かない）は絶対に予約せず、既存予約をキャンセル
        if (!NotificationPlanner.shouldScheduleNotification(event, status, settings, today)) {
            cancelNotification(event.id)
            return
        }

        requestAuthorizationIfNeeded()

        val payload = NotificationPlanner.createPayload(
            event = event,
            status = status,
            matchedChildLabels = matchedChildLabels,
            settings = settings,
        )

        val content = UNMutableNotificationContent().apply {
            setTitle(payload.title)
            setBody(payload.body)
            setSound(UNNotificationSound.defaultSound)
        }

        val dateComponents = NSDateComponents().apply {
            year = payload.triggerDate.year.toLong()
            month = payload.triggerDate.monthNumber.toLong()
            day = payload.triggerDate.dayOfMonth.toLong()
            hour = payload.notifyHour.toLong()
            minute = payload.notifyMinute.toLong()
            second = 0L
        }

        val trigger = UNCalendarNotificationTrigger.triggerWithDateMatchingComponents(
            dateComponents = dateComponents,
            repeats = false,
        )

        val identifier = notificationIdentifierFor(event.id)
        // 既存の同一IDリクエストを一度クリアしてから再登録
        center.removePendingNotificationRequestsWithIdentifiers(listOf(identifier))

        val request = UNNotificationRequest.requestWithIdentifier(
            identifier = identifier,
            content = content,
            trigger = trigger,
        )
        center.addNotificationRequest(request, withCompletionHandler = null)
    }

    override fun cancelNotification(eventId: String) {
        val identifier = notificationIdentifierFor(eventId)
        center.removePendingNotificationRequestsWithIdentifiers(listOf(identifier))
        center.removeDeliveredNotificationsWithIdentifiers(listOf(identifier))
    }

    override fun cancelAllNotifications() {
        center.removeAllPendingNotificationRequests()
        center.removeAllDeliveredNotifications()
    }

    private fun requestAuthorizationIfNeeded() {
        if (authorizationRequested) return
        authorizationRequested = true
        val options = UNAuthorizationOptionAlert or
            UNAuthorizationOptionSound or
            UNAuthorizationOptionBadge
        center.requestAuthorizationWithOptions(options) { _, _ -> }
    }

    companion object {
        fun notificationIdentifierFor(eventId: String): String =
            "maebashi_kosodate_day_before_$eventId"
    }
}
