package jp.maebashi.kosodate.ui.calendar

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.EventBusy
import androidx.compose.material.icons.outlined.LocationOn
import androidx.compose.material.icons.outlined.Schedule
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.LocalTextStyle
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.LineHeightStyle
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import jp.maebashi.kosodate.domain.model.CalendarEventItem
import jp.maebashi.kosodate.domain.model.EventTag
import jp.maebashi.kosodate.domain.model.ParticipationStatus
import jp.maebashi.kosodate.ui.theme.KosodateColors
import jp.maebashi.kosodate.ui.theme.visualStyle
import kotlinx.datetime.LocalDate
import kotlinx.datetime.LocalTime
import kotlinx.datetime.isoDayNumber

@Composable
internal fun SelectedDateListHeader(
    selectedDate: LocalDate,
    eventCount: Int,
    selectedTag: EventTag?,
) {
    val weekNames = listOf("月", "火", "水", "木", "金", "土", "日")
    val dayOfWeekLabel = weekNames[(selectedDate.dayOfWeek.isoDayNumber - 1).coerceIn(0, 6)]

    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 6.dp),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            text = "${selectedDate.monthNumber}月${selectedDate.dayOfMonth}日(${dayOfWeekLabel}) のイベント",
            style = MaterialTheme.typography.titleMedium,
            fontWeight = FontWeight.Bold,
            color = KosodateColors.TextPrimary,
        )

        val filterSuffix = selectedTag?.let { "（#${it.label}）" } ?: ""
        Text(
            text = "${eventCount}件$filterSuffix",
            fontSize = 13.sp,
            fontWeight = FontWeight.SemiBold,
            color = KosodateColors.Primary,
        )
    }
}

@Composable
internal fun EmptyDayEventsPlaceholder(
    selectedTag: EventTag?,
    hasRegisteredChildren: Boolean,
    onOpenSettings: () -> Unit,
) {
    Card(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 8.dp),
        colors = CardDefaults.cardColors(containerColor = KosodateColors.Surface),
        shape = RoundedCornerShape(12.dp),
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(20.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            val message = if (selectedTag != null) {
                "この日に「${selectedTag.label}」タグの該当イベントはありません"
            } else {
                "この日の対象イベントはありません"
            }
            Text(
                text = message,
                fontSize = 14.sp,
                color = KosodateColors.TextSecondary,
                textAlign = TextAlign.Center,
            )
            if (!hasRegisteredChildren) {
                Spacer(modifier = Modifier.height(8.dp))
                TextButton(onClick = onOpenSettings) {
                    Text(
                        text = "子どもの生年月日や対象年齢フィルタを設定する ＞",
                        fontSize = 12.sp,
                        color = KosodateColors.Primary,
                    )
                }
            }
        }
    }
}

/**
 * 選択日のイベントカード
 * - 開催時間、イベント名、会場名
 * - 対象の子どものラベルバッジ（例: 第一子 / 第二子、対象年齢不明確なら 年齢指定なし）
 * - 5つの単一単語タグバッジ（動く・作る・聴く・見る・話す）
 * - 現在の参加ステータスバッジ（「行く」「興味あり」「行かない」）
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun CalendarEventCard(
    item: CalendarEventItem,
    onClick: () -> Unit,
) {
    val event = item.event
    val statusStyle = item.status.visualStyle()

    Card(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 16.dp, vertical = 6.dp)
            .clickable { onClick() },
        colors = CardDefaults.cardColors(containerColor = KosodateColors.Surface),
        elevation = CardDefaults.cardElevation(defaultElevation = 2.dp),
        shape = RoundedCornerShape(14.dp),
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(14.dp)
        ) {
            // 上段：開催時間 ＆ 参加ステータスバッジ（未設定時は非表示・変更はモーダル内のみ）
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(4.dp),
                ) {
                    Icon(
                        imageVector = Icons.Outlined.Schedule,
                        contentDescription = null,
                        tint = KosodateColors.Primary,
                        modifier = Modifier.size(15.dp),
                    )
                    Text(
                        text = formatTimeRange(event.startTime, event.endTime),
                        fontSize = 13.sp,
                        lineHeight = 16.sp,
                        fontWeight = FontWeight.SemiBold,
                        color = KosodateColors.Primary,
                    )
                }

                if (item.status != ParticipationStatus.UNSET) {
                    Surface(
                        color = statusStyle.backgroundColor,
                        shape = RoundedCornerShape(12.dp),
                    ) {
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(4.dp),
                            modifier = Modifier.padding(horizontal = 9.dp, vertical = 4.dp),
                        ) {
                            statusStyle.icon?.let { statusIcon ->
                                Icon(
                                    imageVector = statusIcon,
                                    contentDescription = null,
                                    tint = statusStyle.textColor,
                                    modifier = Modifier.size(14.dp),
                                )
                            }
                            Text(
                                text = statusStyle.label,
                                color = statusStyle.textColor,
                                fontSize = 12.sp,
                                lineHeight = 15.sp,
                                fontWeight = FontWeight.Bold,
                            )
                        }
                    }
                }
            }

            Spacer(modifier = Modifier.height(6.dp))

            // イベント名
            Text(
                text = if (event.isCancelled) "【中止】${event.title}" else event.title,
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.Bold,
                color = if (event.isCancelled) KosodateColors.SundayRed else KosodateColors.TextPrimary,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )

            Spacer(modifier = Modifier.height(4.dp))

            // 会場名
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                Icon(
                    imageVector = Icons.Outlined.LocationOn,
                    contentDescription = null,
                    tint = KosodateColors.TextSecondary,
                    modifier = Modifier.size(15.dp),
                )
                Text(
                    text = event.venueName,
                    fontSize = 13.sp,
                    lineHeight = 16.sp,
                    color = KosodateColors.TextSecondary,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }

            Spacer(modifier = Modifier.height(10.dp))

            // 対象の子どものラベルバッジ ＋ 5つの単一単語タグバッジ
            FlowRow(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                verticalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                // 対象子どもラベルバッジ（第一子 / 第二子 等、または対象年齢不明確なら 年齢指定なし）
                if (item.matchedChildLabels.isNotEmpty()) {
                    item.matchedChildLabels.forEach { childLabel ->
                        Surface(
                            color = KosodateColors.ChildBadgeBg,
                            shape = RoundedCornerShape(6.dp),
                            modifier = Modifier.align(Alignment.CenterVertically),
                        ) {
                            Text(
                                text = childLabel,
                                color = KosodateColors.ChildBadgeText,
                                fontSize = 11.sp,
                                lineHeight = 14.sp,
                                fontWeight = FontWeight.Bold,
                                modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp),
                            )
                        }
                    }
                }

                if (event.isAgeAmbiguous) {
                    Surface(
                        color = KosodateColors.AmbiguousAgeBadgeBg,
                        shape = RoundedCornerShape(6.dp),
                        modifier = Modifier.align(Alignment.CenterVertically),
                    ) {
                        Text(
                            text = "年齢指定なし",
                            color = KosodateColors.AmbiguousAgeBadgeText,
                            fontSize = 11.sp,
                            lineHeight = 14.sp,
                            fontWeight = FontWeight.SemiBold,
                            modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp),
                        )
                    }
                }

                // 5つの単一単語タグバッジ
                event.tags.forEach { tag ->
                    val tagStyle = tag.visualStyle()
                    Surface(
                        color = tagStyle.containerColor,
                        shape = RoundedCornerShape(6.dp),
                        modifier = Modifier.align(Alignment.CenterVertically),
                    ) {
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(3.dp),
                            modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp),
                        ) {
                            Icon(
                                imageVector = tagStyle.icon,
                                contentDescription = null,
                                tint = tagStyle.accentColor,
                                modifier = Modifier.size(13.dp),
                            )
                            Text(
                                text = tag.label,
                                color = tagStyle.accentColor,
                                fontSize = 11.sp,
                                lineHeight = 14.sp,
                                fontWeight = FontWeight.Bold,
                            )
                        }
                    }
                }
            }
        }
    }
}

internal fun formatTimeRange(startTime: LocalTime?, endTime: LocalTime?): String {
    if (startTime == null && endTime == null) return "時間指定なし"
    val startStr = startTime?.let { formatLocalTime(it) } ?: ""
    val endStr = endTime?.let { formatLocalTime(it) } ?: ""
    return when {
        startStr.isNotEmpty() && endStr.isNotEmpty() -> "$startStr〜$endStr"
        startStr.isNotEmpty() -> "$startStr〜"
        else -> "〜$endStr"
    }
}

internal fun formatLocalTime(time: LocalTime): String {
    val h = time.hour.toString().padStart(2, '0')
    val m = time.minute.toString().padStart(2, '0')
    return "$h:$m"
}
