package jp.maebashi.kosodate.platform

import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import jp.maebashi.kosodate.domain.model.ChildEvent
import kotlinx.cinterop.ExperimentalForeignApi
import platform.EventKit.EKEvent
import platform.EventKit.EKEventStore
import platform.EventKitUI.EKEventEditViewAction
import platform.EventKitUI.EKEventEditViewController
import platform.EventKitUI.EKEventEditViewDelegateProtocol
import platform.Foundation.NSCalendar
import platform.Foundation.NSCalendarIdentifierGregorian
import platform.Foundation.NSDate
import platform.Foundation.NSDateComponents
import platform.Foundation.NSTimeZone
import platform.Foundation.NSURL
import platform.Foundation.dateWithTimeIntervalSince1970
import platform.Foundation.timeZoneWithName
import platform.UIKit.UIApplication
import platform.UIKit.UIUserInterfaceStyle
import platform.UIKit.UIViewController
import platform.UIKit.UIWindow
import platform.UIKit.UIWindowScene
import platform.darwin.NSObject

/**
 * `EKEventEditViewController.editViewDelegate` は弱参照（weak）のため、
 * シートが閉じるまで強参照を保持して「キャンセル」「追加」のコールバックを確実に受け取る。
 */
private object ActiveCalendarEditDelegateHolder {
    var delegate: CalendarEditViewDelegate? = null
}

private class CalendarEditViewDelegate(
    private val onFinish: () -> Unit,
) : NSObject(), EKEventEditViewDelegateProtocol {
    override fun eventEditViewController(
        controller: EKEventEditViewController,
        didCompleteWithAction: EKEventEditViewAction,
    ) {
        controller.dismissViewControllerAnimated(true) {
            onFinish()
        }
    }
}

/**
 * iOS 向けカレンダー追加実装。
 * iOS 標準の `EKEventEditViewController`（EventKitUI）をモーダル表示し、
 * ユーザーが内容・登録先カレンダーを確認して「追加」を押すだけで標準カレンダーへ登録できる。
 */
@OptIn(ExperimentalForeignApi::class)
@Composable
actual fun rememberAddToCalendarAction(): (ChildEvent) -> Unit = remember {
    { event ->
        val presenter = findTopMostCalendarPresenter()
        if (presenter != null) {
            val payload = buildCalendarExportPayload(event)
            val eventStore = EKEventStore()
            val ekEvent = EKEvent.eventWithEventStore(eventStore).apply {
                title = payload.title
                if (payload.location.isNotEmpty()) {
                    location = payload.location
                }
                if (payload.notes.isNotEmpty()) {
                    notes = payload.notes
                }
                payload.url?.let { urlStr ->
                    URL = NSURL.URLWithString(urlStr)
                }
                allDay = payload.isAllDay
                if (payload.isAllDay) {
                    val calendar = NSCalendar(calendarIdentifier = NSCalendarIdentifierGregorian).apply {
                        NSTimeZone.timeZoneWithName("Asia/Tokyo")?.let { timeZone = it }
                    }
                    val startComp = NSDateComponents().apply {
                        year = payload.eventDate.year.toLong()
                        month = payload.eventDate.monthNumber.toLong()
                        day = payload.eventDate.dayOfMonth.toLong()
                        hour = 0L
                        minute = 0L
                        second = 0L
                    }
                    val endComp = NSDateComponents().apply {
                        year = payload.eventDate.year.toLong()
                        month = payload.eventDate.monthNumber.toLong()
                        day = payload.eventDate.dayOfMonth.toLong()
                        hour = 23L
                        minute = 59L
                        second = 0L
                    }
                    startDate = calendar.dateFromComponents(startComp)
                    endDate = calendar.dateFromComponents(endComp)
                } else {
                    startDate = NSDate.dateWithTimeIntervalSince1970(payload.startEpochMillis / 1000.0)
                    endDate = NSDate.dateWithTimeIntervalSince1970(payload.endEpochMillis / 1000.0)
                }
            }

            val delegate = CalendarEditViewDelegate {
                ActiveCalendarEditDelegateHolder.delegate = null
            }
            ActiveCalendarEditDelegateHolder.delegate = delegate

            val editController = EKEventEditViewController().apply {
                this.eventStore = eventStore
                this.event = ekEvent
                this.editViewDelegate = delegate
                this.overrideUserInterfaceStyle = UIUserInterfaceStyle.UIUserInterfaceStyleLight
            }

            presenter.presentViewController(editController, animated = true, completion = null)
        }
    }
}

@OptIn(ExperimentalForeignApi::class)
private fun findTopMostCalendarPresenter(): UIViewController? {
    val connectedScenes = UIApplication.sharedApplication.connectedScenes
    val windowScene = connectedScenes
        .filterIsInstance<UIWindowScene>()
        .firstOrNull()
    val keyWindow = windowScene?.windows
        ?.filterIsInstance<UIWindow>()
        ?.firstOrNull { it.isKeyWindow() }
        ?: UIApplication.sharedApplication.keyWindow
    var topController = keyWindow?.rootViewController
    while (topController?.presentedViewController != null) {
        topController = topController.presentedViewController
    }
    return topController
}
