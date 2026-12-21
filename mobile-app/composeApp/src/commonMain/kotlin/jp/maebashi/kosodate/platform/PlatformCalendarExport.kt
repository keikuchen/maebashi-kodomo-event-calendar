package jp.maebashi.kosodate.platform

import androidx.compose.runtime.Composable
import jp.maebashi.kosodate.domain.model.ChildEvent
import kotlinx.datetime.DatePeriod
import kotlinx.datetime.LocalDate
import kotlinx.datetime.LocalDateTime
import kotlinx.datetime.LocalTime
import kotlinx.datetime.TimeZone
import kotlinx.datetime.plus
import kotlinx.datetime.toInstant

/**
 * OS 標準カレンダー登録用の正規化済みペイロード
 * - 時刻指定あり: JST の正確な開始〜終了エポックミリ秒（終了時刻未指定時は開始＋1時間）
 * - 時刻指定なし（終日）:
 *   - Android CalendarContract 向けに UTC 00:00〜翌日 00:00 を [startEpochMillis]/[endEpochMillis] へ格納
 *   - iOS EventKit 向けに [eventDate] のローカル日付コンポーネントを使用
 */
data class CalendarExportPayload(
    val title: String,
    val location: String,
    val notes: String,
    val url: String?,
    val eventDate: LocalDate,
    val startTime: LocalTime?,
    val endTime: LocalTime?,
    val isAllDay: Boolean,
    val startEpochMillis: Long,
    val endEpochMillis: Long,
)

private val JST_TIME_ZONE = TimeZone.of("Asia/Tokyo")
private const val DEFAULT_TIMED_EVENT_DURATION_MILLIS = 60L * 60L * 1000L

fun buildCalendarExportPayload(event: ChildEvent): CalendarExportPayload {
    val cleanTitle = if (event.isCancelled) "【中止】${event.title}" else event.title
    val cleanVenue = event.venueName.trim()
    val cleanAddress = event.address?.trim().orEmpty()
    val location = when {
        cleanVenue.isNotEmpty() && cleanAddress.isNotEmpty() && !cleanVenue.contains(cleanAddress) ->
            "$cleanVenue（$cleanAddress）"
        cleanVenue.isNotEmpty() -> cleanVenue
        else -> cleanAddress
    }

    val cleanUrl = event.primarySourceUrl.trim().takeIf { it.isNotEmpty() }
    val notesParts = buildList {
        val summary = event.summary.trim()
        if (summary.isNotEmpty()) {
            add(summary)
        }
        if (cleanUrl != null) {
            add("詳細: $cleanUrl")
        }
    }

    val startTime = event.startTime
    val endTime = event.endTime
    val isAllDay = startTime == null
    val (startMillis, endMillis) = if (startTime != null) {
        val startMs = LocalDateTime(event.eventDate, startTime)
            .toInstant(JST_TIME_ZONE)
            .toEpochMilliseconds()
        val endMs = if (endTime != null && endTime > startTime) {
            LocalDateTime(event.eventDate, endTime)
                .toInstant(JST_TIME_ZONE)
                .toEpochMilliseconds()
        } else {
            startMs + DEFAULT_TIMED_EVENT_DURATION_MILLIS
        }
        startMs to endMs
    } else {
        // Android CalendarContract の終日イベント仕様に合わせ、UTC の 00:00 〜 翌日 00:00 とする
        val startMs = LocalDateTime(event.eventDate, LocalTime(0, 0))
            .toInstant(TimeZone.UTC)
            .toEpochMilliseconds()
        val endMs = LocalDateTime(event.eventDate.plus(DatePeriod(days = 1)), LocalTime(0, 0))
            .toInstant(TimeZone.UTC)
            .toEpochMilliseconds()
        startMs to endMs
    }

    return CalendarExportPayload(
        title = cleanTitle,
        location = location,
        notes = notesParts.joinToString("\n\n"),
        url = cleanUrl,
        eventDate = event.eventDate,
        startTime = startTime,
        endTime = endTime,
        isAllDay = isAllDay,
        startEpochMillis = startMillis,
        endEpochMillis = endMillis,
    )
}

/**
 * 対象のイベントを OS 標準カレンダー（または既定カレンダーアプリ）の登録画面へ渡すアクションを返す
 * - Android: `CalendarContract.Events.CONTENT_URI` への `ACTION_INSERT`（権限不要）
 * - iOS: `EKEventEditViewController`（EventKitUI 標準シート）を表示
 */
@Composable
expect fun rememberAddToCalendarAction(): (ChildEvent) -> Unit
