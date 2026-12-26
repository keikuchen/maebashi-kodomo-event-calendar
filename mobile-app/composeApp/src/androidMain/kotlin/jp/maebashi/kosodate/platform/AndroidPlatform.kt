package jp.maebashi.kosodate.platform

import android.Manifest
import android.app.AlarmManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import jp.maebashi.kosodate.MainActivity
import jp.maebashi.kosodate.data.AndroidEventCacheStorage
import jp.maebashi.kosodate.data.AndroidUserStateStorage
import jp.maebashi.kosodate.domain.model.ChildEvent
import jp.maebashi.kosodate.domain.model.EventDataSourceMode
import jp.maebashi.kosodate.domain.model.ParticipationStatus
import jp.maebashi.kosodate.domain.model.UserSettings
import jp.maebashi.kosodate.domain.repository.ExternalUrlLauncher
import jp.maebashi.kosodate.domain.repository.LocalNotificationScheduler
import jp.maebashi.kosodate.domain.usecase.AgeFilterEngine
import jp.maebashi.kosodate.domain.usecase.NotificationPlanner
import kotlinx.datetime.Clock
import kotlinx.datetime.LocalDate
import kotlinx.datetime.TimeZone
import kotlinx.datetime.toLocalDateTime
import java.util.Calendar
import java.util.TimeZone as JavaTimeZone

/**
 * Android向け外部ブラウザ起動実装（Custom Tabs インテント互換の ACTION_VIEW）
 */
class AndroidExternalUrlLauncher(
    private val context: Context,
) : ExternalUrlLauncher {

    override fun openUrl(url: String) {
        val trimmed = url.trim()
        if (trimmed.isEmpty()) return

        runCatching {
            val uri = Uri.parse(trimmed)
            val intent = Intent(Intent.ACTION_VIEW, uri).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                // Custom Tabs セッション用のエクストラを付与（対応ブラウザで高速表示）
                putExtra("android.support.customtabs.extra.TITLE_VISIBILITY", 1)
            }
            context.startActivity(intent)
        }
    }

    override fun openMap(query: String) {
        val trimmed = query.trim()
        if (trimmed.isEmpty()) return

        val encoded = Uri.encode(trimmed)
        val launched = runCatching {
            val geoUri = Uri.parse("geo:0,0?q=$encoded")
            val intent = Intent(Intent.ACTION_VIEW, geoUri).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            context.startActivity(intent)
        }.isSuccess

        if (!launched) {
            openUrl("https://www.google.com/maps/search/?api=1&query=$encoded")
        }
    }
}

/**
 * Android向け前日ローカル通知スケジューラ実装
 * - [AlarmManager] と [NotificationManagerCompat] を連携
 * - 「行く (GOING)」「興味あり (INTERESTED)」のみ前日の指定時刻に予約
 * - 「未設定 (UNSET)」「行かない (NOT_GOING)」は確実に予約解除
 */
class AndroidLocalNotificationScheduler(
    private val context: Context,
) : LocalNotificationScheduler {

    private val scheduledEventIds = mutableSetOf<String>()

    init {
        ensureNotificationChannel(context)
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

        val triggerCalendar = Calendar.getInstance(JavaTimeZone.getTimeZone("Asia/Tokyo")).apply {
            set(Calendar.YEAR, payload.triggerDate.year)
            set(Calendar.MONTH, payload.triggerDate.monthNumber - 1)
            set(Calendar.DAY_OF_MONTH, payload.triggerDate.dayOfMonth)
            set(Calendar.HOUR_OF_DAY, payload.notifyHour)
            set(Calendar.MINUTE, payload.notifyMinute)
            set(Calendar.SECOND, 0)
            set(Calendar.MILLISECOND, 0)
        }

        val triggerAtMillis = triggerCalendar.timeInMillis
        // 過去時刻の AlarmManager 登録による即時発火を OS 層でも二重ガードする
        if (triggerAtMillis <= System.currentTimeMillis()) {
            cancelNotification(event.id)
            return
        }
        val pendingIntent = buildAlarmPendingIntent(
            context = context,
            eventId = event.id,
            title = payload.title,
            body = payload.body,
            flags = PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        ) ?: return

        val alarmManager = context.getSystemService(Context.ALARM_SERVICE) as? AlarmManager
        if (alarmManager != null) {
            runCatching {
                alarmManager.setAndAllowWhileIdle(
                    AlarmManager.RTC_WAKEUP,
                    triggerAtMillis,
                    pendingIntent,
                )
                scheduledEventIds.add(event.id)
            }
        }
    }

    override fun cancelNotification(eventId: String) {
        scheduledEventIds.remove(eventId)
        val alarmManager = context.getSystemService(Context.ALARM_SERVICE) as? AlarmManager
        val pendingIntent = buildAlarmPendingIntent(
            context = context,
            eventId = eventId,
            title = "",
            body = "",
            flags = PendingIntent.FLAG_NO_CREATE or PendingIntent.FLAG_IMMUTABLE,
        )
        if (pendingIntent != null) {
            alarmManager?.cancel(pendingIntent)
            pendingIntent.cancel()
        }
        NotificationManagerCompat.from(context).cancel(notificationIdFor(eventId))
    }

    override fun cancelAllNotifications() {
        val currentIds = scheduledEventIds.toList()
        currentIds.forEach { cancelNotification(it) }
        scheduledEventIds.clear()
        NotificationManagerCompat.from(context).cancelAll()
    }

    companion object {
        const val CHANNEL_ID = "maebashi_kosodate_day_before_channel"
        const val CHANNEL_NAME = "明日のイベント前日通知"
        const val EXTRA_EVENT_ID = "extra_event_id"
        const val EXTRA_TITLE = "extra_title"
        const val EXTRA_BODY = "extra_body"

        fun notificationIdFor(eventId: String): Int = eventId.hashCode()

        fun ensureNotificationChannel(context: Context) {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                val manager = context.getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager
                    ?: return
                val channel = NotificationChannel(
                    CHANNEL_ID,
                    CHANNEL_NAME,
                    NotificationManager.IMPORTANCE_DEFAULT,
                ).apply {
                    description = "「行く」「興味あり」に設定したイベントの前日リマインド通知"
                }
                manager.createNotificationChannel(channel)
            }
        }

        internal fun buildAlarmPendingIntent(
            context: Context,
            eventId: String,
            title: String,
            body: String,
            flags: Int,
        ): PendingIntent? {
            val intent = Intent(context, DayBeforeNotificationReceiver::class.java).apply {
                action = "jp.maebashi.kosodate.ACTION_DAY_BEFORE_NOTIFY_$eventId"
                putExtra(EXTRA_EVENT_ID, eventId)
                putExtra(EXTRA_TITLE, title)
                putExtra(EXTRA_BODY, body)
            }
            return PendingIntent.getBroadcast(
                context,
                notificationIdFor(eventId),
                intent,
                flags,
            )
        }
    }
}

/**
 * AlarmManager から前日指定時刻に呼び出され、ステータスバーへ通知を表示する BroadcastReceiver
 */
class DayBeforeNotificationReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val eventId = intent.getStringExtra(AndroidLocalNotificationScheduler.EXTRA_EVENT_ID) ?: return
        val title = intent.getStringExtra(AndroidLocalNotificationScheduler.EXTRA_TITLE) ?: return
        val body = intent.getStringExtra(AndroidLocalNotificationScheduler.EXTRA_BODY) ?: return

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            val granted = ContextCompat.checkSelfPermission(
                context,
                Manifest.permission.POST_NOTIFICATIONS,
            ) == PackageManager.PERMISSION_GRANTED
            if (!granted) return
        }

        AndroidLocalNotificationScheduler.ensureNotificationChannel(context)

        val openEventIntent = Intent(context, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or
                Intent.FLAG_ACTIVITY_CLEAR_TOP or
                Intent.FLAG_ACTIVITY_SINGLE_TOP
            putExtra(AndroidLocalNotificationScheduler.EXTRA_EVENT_ID, eventId)
        }
        val contentPendingIntent = PendingIntent.getActivity(
            context,
            AndroidLocalNotificationScheduler.notificationIdFor(eventId),
            openEventIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )

        val notification = NotificationCompat.Builder(
            context,
            AndroidLocalNotificationScheduler.CHANNEL_ID,
        )
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle(title)
            .setContentText(body)
            .setStyle(NotificationCompat.BigTextStyle().bigText(body))
            .setContentIntent(contentPendingIntent)
            .setPriority(NotificationCompat.PRIORITY_DEFAULT)
            .setAutoCancel(true)
            .build()

        runCatching {
            NotificationManagerCompat.from(context).notify(
                AndroidLocalNotificationScheduler.notificationIdFor(eventId),
                notification,
            )
        }
    }
}

/**
 * 端末再起動 (BOOT_COMPLETED) やアプリ更新 (MY_PACKAGE_REPLACED) 後に、
 * 永続化されたユーザー設定・参加ステータスとローカルキャッシュから
 * AlarmManager の前日通知予約を再登録する BroadcastReceiver
 */
class BootCompletedNotificationReschedulerReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val action = intent.action
        if (action != Intent.ACTION_BOOT_COMPLETED &&
            action != Intent.ACTION_MY_PACKAGE_REPLACED
        ) {
            return
        }

        runCatching {
            val appContext = context.applicationContext
            val userState = AndroidUserStateStorage(appContext).load() ?: return
            if (!userState.settings.pushEnabled) return

            val defaultMode = if (provideAndroidDevRemoteDataSource() != null) {
                EventDataSourceMode.DEV_BRANCH
            } else {
                EventDataSourceMode.PRODUCTION
            }
            val cachedEvents = AndroidEventCacheStorage(appContext)
                .load(defaultMode)
                ?.feed
                ?.events
                .orEmpty()
            if (cachedEvents.isEmpty()) return

            val nowJst = Clock.System.now().toLocalDateTime(TimeZone.of("Asia/Tokyo"))
            val matchedLabelsByEventId = cachedEvents.associate { event ->
                val (_, labels) = AgeFilterEngine.evaluateEventForChildren(
                    event = event,
                    children = userState.children,
                    includeAmbiguousAge = userState.settings.includeAmbiguousAge,
                )
                event.id to labels
            }

            NotificationPlanner.syncAllNotifications(
                scheduler = AndroidLocalNotificationScheduler(appContext),
                events = cachedEvents,
                statuses = userState.statuses,
                matchedLabelsByEventId = matchedLabelsByEventId,
                settings = userState.settings,
                today = nowJst.date,
                nowTime = nowJst.time,
            )
        }
    }
}
