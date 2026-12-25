package jp.maebashi.kosodate.ui.calendar

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import jp.maebashi.kosodate.domain.model.CalendarEventItem
import jp.maebashi.kosodate.domain.model.ParticipationStatus
import jp.maebashi.kosodate.ui.theme.KosodateColors
import jp.maebashi.kosodate.ui.viewmodel.KosodateViewModel
import kotlinx.datetime.DatePeriod
import kotlinx.datetime.LocalDate
import kotlinx.datetime.isoDayNumber
import kotlinx.datetime.minus
import kotlinx.datetime.plus

@Composable
internal fun MonthCalendarGrid(
    year: Int,
    month: Int,
    today: LocalDate,
    selectedDate: LocalDate,
    eventsByDate: Map<LocalDate, List<CalendarEventItem>>,
    onSelectDate: (LocalDate) -> Unit,
) {
    val firstDayOfMonth = LocalDate(year, month, 1)
    val nextMonthFirst = firstDayOfMonth.plus(DatePeriod(months = 1))
    val daysInMonth = nextMonthFirst.minus(DatePeriod(days = 1)).dayOfMonth
    val leadingEmptyCount = firstDayOfMonth.dayOfWeek.isoDayNumber % 7
    val dayOfWeekHeaders = listOf("日", "月", "火", "水", "木", "金", "土")

    Card(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 12.dp, vertical = 10.dp),
        colors = CardDefaults.cardColors(containerColor = KosodateColors.Surface),
        elevation = CardDefaults.cardElevation(defaultElevation = 1.dp),
        shape = RoundedCornerShape(14.dp),
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 8.dp, vertical = 10.dp)
        ) {
            // 曜日ヘッダー行
            Row(modifier = Modifier.fillMaxWidth()) {
                dayOfWeekHeaders.forEachIndexed { index, label ->
                    val headerColor = when (index) {
                        0 -> KosodateColors.SundayRed
                        6 -> KosodateColors.SaturdayBlue
                        else -> KosodateColors.TextSecondary
                    }
                    Text(
                        text = label,
                        modifier = Modifier.weight(1f),
                        textAlign = TextAlign.Center,
                        fontSize = 12.sp,
                        fontWeight = FontWeight.Bold,
                        color = headerColor,
                    )
                }
            }

            Spacer(modifier = Modifier.height(6.dp))

            // 週ごとの7列セル描画（横スワイプ時に高さが変動しないよう最大6週で固定）
            for (week in 0 until FIXED_CALENDAR_WEEKS) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(2.dp),
                ) {
                    for (dayOfWeekIndex in 0 until 7) {
                        val cellIndex = week * 7 + dayOfWeekIndex
                        val dayNumber = cellIndex - leadingEmptyCount + 1
                        if (dayNumber in 1..daysInMonth) {
                            val cellDate = LocalDate(year, month, dayNumber)
                            val dayEvents = eventsByDate[cellDate].orEmpty()
                            CalendarDayCell(
                                date = cellDate,
                                dayOfWeekIndex = dayOfWeekIndex,
                                isToday = cellDate == today,
                                isSelected = cellDate == selectedDate,
                                dayEvents = dayEvents,
                                onClick = { onSelectDate(cellDate) },
                                modifier = Modifier.weight(1f),
                            )
                        } else {
                            Box(
                                modifier = Modifier
                                    .weight(1f)
                                    .height(58.dp)
                            )
                        }
                    }
                }
            }

            Spacer(modifier = Modifier.height(6.dp))

            // ドット凡例
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 6.dp),
                horizontalArrangement = Arrangement.End,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                StatusLegendDot(color = KosodateColors.StatusGoingDot, label = "行く")
                Spacer(modifier = Modifier.width(12.dp))
                StatusLegendDot(color = KosodateColors.StatusInterestedDot, label = "興味あり")
            }
        }
    }
}
@Composable
private fun StatusLegendDot(
    color: Color,
    label: String,
) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Box(
            modifier = Modifier
                .size(8.dp)
                .clip(CircleShape)
                .background(color)
        )
        Spacer(modifier = Modifier.width(4.dp))
        Text(
            text = label,
            fontSize = 11.sp,
            lineHeight = 14.sp,
            color = KosodateColors.TextSecondary,
        )
    }
}

@Composable
private fun CalendarDayCell(
    date: LocalDate,
    dayOfWeekIndex: Int,
    isToday: Boolean,
    isSelected: Boolean,
    dayEvents: List<CalendarEventItem>,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val hasGoing = dayEvents.any { it.status == ParticipationStatus.GOING }
    val hasInterested = dayEvents.any { it.status == ParticipationStatus.INTERESTED }
    val eventCount = dayEvents.size

    val backgroundColor = when {
        isSelected -> KosodateColors.PrimaryContainer
        isToday -> KosodateColors.SecondaryContainer.copy(alpha = 0.55f)
        else -> Color.Transparent
    }

    val borderColor = when {
        isSelected -> KosodateColors.Primary
        isToday -> KosodateColors.Secondary
        else -> Color.Transparent
    }

    val dayTextColor = when {
        isSelected -> KosodateColors.OnPrimaryContainer
        dayOfWeekIndex == 0 -> KosodateColors.SundayRed
        dayOfWeekIndex == 6 -> KosodateColors.SaturdayBlue
        else -> KosodateColors.TextPrimary
    }

    Column(
        modifier = modifier
            .height(58.dp)
            .clip(RoundedCornerShape(8.dp))
            .background(backgroundColor)
            .border(
                width = if (isSelected || isToday) 1.5.dp else 0.dp,
                color = borderColor,
                shape = RoundedCornerShape(8.dp),
            )
            .clickable { onClick() }
            .padding(vertical = 4.dp, horizontal = 2.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.SpaceBetween,
    ) {
        Text(
            text = date.dayOfMonth.toString(),
            fontSize = 13.sp,
            fontWeight = if (isSelected || isToday) FontWeight.Bold else FontWeight.Medium,
            color = dayTextColor,
        )

        if (eventCount > 0) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.Center,
            ) {
                if (hasGoing) {
                    Box(
                        modifier = Modifier
                            .size(7.dp)
                            .clip(CircleShape)
                            .background(KosodateColors.StatusGoingDot)
                    )
                    Spacer(modifier = Modifier.width(2.dp))
                }
                if (hasInterested) {
                    Box(
                        modifier = Modifier
                            .size(7.dp)
                            .clip(CircleShape)
                            .background(KosodateColors.StatusInterestedDot)
                    )
                    Spacer(modifier = Modifier.width(2.dp))
                }
            }

            Surface(
                color = if (isSelected) KosodateColors.Primary else KosodateColors.SurfaceVariant,
                shape = RoundedCornerShape(6.dp),
            ) {
                Text(
                    text = "${eventCount}件",
                    fontSize = 10.sp,
                    lineHeight = 12.sp,
                    fontWeight = FontWeight.SemiBold,
                    color = if (isSelected) KosodateColors.OnPrimary else KosodateColors.TextSecondary,
                    modifier = Modifier.padding(horizontal = 4.dp, vertical = 2.dp),
                )
            }
        } else {
            Spacer(modifier = Modifier.height(14.dp))
        }
    }
}
