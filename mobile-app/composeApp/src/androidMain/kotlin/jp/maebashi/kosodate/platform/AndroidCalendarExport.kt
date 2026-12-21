package jp.maebashi.kosodate.platform

import android.content.Intent
import android.provider.CalendarContract
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.platform.LocalContext
import jp.maebashi.kosodate.domain.model.ChildEvent

/**
 * Android 向けカレンダー追加実装。
 * `CalendarContract.Events.CONTENT_URI` へ `ACTION_INSERT` を送ることで、
 * 危険なカレンダー権限を一切要求せず、Google カレンダー等の標準カレンダー登録画面を開く。
 */
@Composable
actual fun rememberAddToCalendarAction(): (ChildEvent) -> Unit {
    val context = LocalContext.current
    return remember(context) {
        { event ->
            val payload = buildCalendarExportPayload(event)
            val intent = Intent(Intent.ACTION_INSERT).apply {
                data = CalendarContract.Events.CONTENT_URI
                putExtra(CalendarContract.Events.TITLE, payload.title)
                if (payload.location.isNotEmpty()) {
                    putExtra(CalendarContract.Events.EVENT_LOCATION, payload.location)
                }
                if (payload.notes.isNotEmpty()) {
                    putExtra(CalendarContract.Events.DESCRIPTION, payload.notes)
                }
                putExtra(CalendarContract.EXTRA_EVENT_ALL_DAY, payload.isAllDay)
                putExtra(CalendarContract.EXTRA_EVENT_BEGIN_TIME, payload.startEpochMillis)
                putExtra(CalendarContract.EXTRA_EVENT_END_TIME, payload.endEpochMillis)
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            runCatching {
                context.startActivity(intent)
            }
        }
    }
}
