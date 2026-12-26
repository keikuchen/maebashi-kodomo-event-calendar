package jp.maebashi.kosodate.platform

import jp.maebashi.kosodate.domain.model.ChildEvent
import jp.maebashi.kosodate.domain.model.ParticipationStatus
import jp.maebashi.kosodate.domain.model.UserSettings
import jp.maebashi.kosodate.domain.repository.ExternalUrlLauncher
import jp.maebashi.kosodate.domain.repository.LocalNotificationScheduler
import jp.maebashi.kosodate.domain.usecase.NotificationPlanner
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.datetime.LocalDate
import platform.Foundation.NSCalendar
import platform.Foundation.NSCalendarIdentifierGregorian
import platform.Foundation.NSDateComponents
import platform.Foundation.NSTimeZone
import platform.Foundation.NSURL
import platform.Foundation.localTimeZone
import platform.Foundation.timeIntervalSinceNow
import platform.Foundation.timeZoneWithName
import platform.UIKit.UIApplication
import platform.UserNotifications.UNAuthorizationOptionAlert
import platform.UserNotifications.UNAuthorizationOptionBadge
import platform.UserNotifications.UNAuthorizationOptionSound
import platform.UserNotifications.UNCalendarNotificationTrigger
import platform.UserNotifications.UNMutableNotificationContent
import platform.UserNotifications.UNNotification
import platform.UserNotifications.UNNotificationPresentationOptionBanner
import platform.UserNotifications.UNNotificationPresentationOptionList
import platform.UserNotifications.UNNotificationPresentationOptionSound
import platform.UserNotifications.UNNotificationPresentationOptions
import platform.UserNotifications.UNNotificationRequest
import platform.UserNotifications.UNNotificationResponse
import platform.UserNotifications.UNNotificationSound
import platform.UserNotifications.UNUserNotificationCenter
import platform.UserNotifications.UNUserNotificationCenterDelegateProtocol
import platform.darwin.NSObject

/**
 * iOS の通知デリゲートと通知タップ時の遷移イベントIDを管理するブリッジ
 * - `UNUserNotificationCenter.delegate` は weak 参照のため、シングルトンで強参照を保持する
 */
object IosNotificationBridge {
    internal const val USER_INFO_EVENT_ID = "eventId"

    private val _tappedEventId = MutableStateFlow<String?>(null)
    val tappedEventId: StateFlow<String?> = _tappedEventId.asStateFlow()

    private val delegate = IosNotificationCenterDelegate()
    private var delegateInstalled = false

    fun installDelegateIfNeeded() {
        if (delegateInstalled) return
        delegateInstalled = true
        UNUserNotificationCenter.currentNotificationCenter().delegate = delegate
    }

    internal fun onNotificationTapped(eventId: String) {
        if (eventId.isNotBlank()) {
            _tappedEventId.value = eventId
        }
    }

    fun consumeTappedEventId() {
        _tappedEventId.value = null
    }
}

private class IosNotificationCenterDelegate :
    NSObject(),
    UNUserNotificationCenterDelegateProtocol {

    override fun userNotificationCenter(
        center: UNUserNotificationCenter,
        willPresentNotification: UNNotification,
        withCompletionHandler: (UNNotificationPresentationOptions) -> Unit,
    ) {
        withCompletionHandler(
            UNNotificationPresentationOptionBanner or
                UNNotificationPresentationOptionList or
                UNNotificationPresentationOptionSound,
        )
    }

    override fun userNotificationCenter(
        center: UNUserNotificationCenter,
        didReceiveNotificationResponse: UNNotificationResponse,
        withCompletionHandler: () -> Unit,
    ) {
        val eventId = didReceiveNotificationResponse.notification.request.content
            .userInfo[IosNotificationBridge.USER_INFO_EVENT_ID] as? String
        if (!eventId.isNullOrBlank()) {
            IosNotificationBridge.onNotificationTapped(eventId)
        }
        withCompletionHandler()
    }
}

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

    override fun openMap(query: String) {
        val trimmed = query.trim()
        if (trimmed.isEmpty()) return
        val encoded = encodePercentUriComponent(trimmed)
        // iOS 26.2+（日本）/ 18.4+（EU）の「デフォルトのナビゲーションアプリ」設定（Google マップ等）を尊重する公式スキーム
        val defaultNavUrl = NSURL.URLWithString("geo-navigation:///place?address=$encoded")
        // 非対応 OS バージョン・地域では OS 標準の Apple マップへ自動フォールバック
        val appleMapsUrl = NSURL.URLWithString("https://maps.apple.com/?q=$encoded")

        if (defaultNavUrl != null) {
            UIApplication.sharedApplication.openURL(
                url = defaultNavUrl,
                options = emptyMap<Any?, Any>(),
                completionHandler = { success ->
                    if (!success && appleMapsUrl != null) {
                        UIApplication.sharedApplication.openURL(
                            url = appleMapsUrl,
                            options = emptyMap<Any?, Any>(),
                            completionHandler = null,
                        )
                    }
                },
            )
        } else if (appleMapsUrl != null) {
            UIApplication.sharedApplication.openURL(
                url = appleMapsUrl,
                options = emptyMap<Any?, Any>(),
                completionHandler = null,
            )
        }
    }
}

private fun encodePercentUriComponent(value: String): String {
    val hex = "0123456789ABCDEF"
    val bytes = value.encodeToByteArray()
    val sb = StringBuilder(bytes.size * 2)
    for (b in bytes) {
        val code = b.toInt() and 0xFF
        val ch = code.toChar()
        if ((ch in 'A'..'Z') || (ch in 'a'..'z') || (ch in '0'..'9') || ch == '-' || ch == '_' || ch == '.' || ch == '~') {
            sb.append(ch)
        } else {
            sb.append('%')
            sb.append(hex[(code ushr 4) and 0x0F])
            sb.append(hex[code and 0x0F])
        }
    }
    return sb.toString()
}

/**
 * iOS向け前日ローカル通知スケジューラ実装
 * - [UNUserNotificationCenter] と [UNCalendarNotificationTrigger] を利用して前日の指定時刻に予約
 * - 「行く (GOING)」「興味あり (INTERESTED)」のみ通知予約を登録
 * - 「未設定 (UNSET)」「行かない (NOT_GOING)」は確実に通知予約をキャンセル
 * - 発火予定時刻が現在時刻以前（過去時刻）の場合は即時発火を防ぐため予約をスキップする
 */
class IosLocalNotificationScheduler : LocalNotificationScheduler {

    private val center: UNUserNotificationCenter
        get() = UNUserNotificationCenter.currentNotificationCenter()

    private var authorizationRequested = false

    init {
        IosNotificationBridge.installDelegateIfNeeded()
    }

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

        val payload = NotificationPlanner.createPayload(
            event = event,
            status = status,
            matchedChildLabels = matchedChildLabels,
            settings = settings,
        )

        val jstTimeZone = NSTimeZone.timeZoneWithName("Asia/Tokyo") ?: NSTimeZone.localTimeZone
        val dateComponents = NSDateComponents().apply {
            timeZone = jstTimeZone
            year = payload.triggerDate.year.toLong()
            month = payload.triggerDate.monthNumber.toLong()
            day = payload.triggerDate.dayOfMonth.toLong()
            hour = payload.notifyHour.toLong()
            minute = payload.notifyMinute.toLong()
            second = 0L
        }

        // 過去時刻の通知登録による意図しない挙動をOS層でも二重ガードする
        val gregorianCalendar = NSCalendar(calendarIdentifier = NSCalendarIdentifierGregorian).apply {
            timeZone = jstTimeZone
        }
        val triggerNsDate = gregorianCalendar.dateFromComponents(dateComponents)
        if (triggerNsDate == null || triggerNsDate.timeIntervalSinceNow <= 0.0) {
            cancelNotification(event.id)
            return
        }

        requestAuthorizationIfNeeded()

        val content = UNMutableNotificationContent().apply {
            setTitle(payload.title)
            setBody(payload.body)
            setSound(UNNotificationSound.defaultSound)
            setUserInfo(mapOf(IosNotificationBridge.USER_INFO_EVENT_ID to event.id))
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
