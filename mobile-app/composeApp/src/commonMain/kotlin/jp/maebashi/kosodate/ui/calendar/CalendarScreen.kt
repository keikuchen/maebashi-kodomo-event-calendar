package jp.maebashi.kosodate.ui.calendar

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.asPaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.outlined.Code
import androidx.compose.material.icons.outlined.LocationOn
import androidx.compose.material.icons.outlined.Schedule
import androidx.compose.material.icons.rounded.WarningAmber
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import jp.maebashi.kosodate.domain.model.CalendarEventItem
import jp.maebashi.kosodate.domain.model.EventDataSourceMode
import jp.maebashi.kosodate.domain.model.EventTag
import jp.maebashi.kosodate.domain.model.ParticipationStatus
import jp.maebashi.kosodate.ui.theme.KosodateColors
import jp.maebashi.kosodate.ui.theme.visualStyle
import jp.maebashi.kosodate.ui.viewmodel.KosodateUiState
import kotlinx.datetime.DatePeriod
import kotlinx.datetime.LocalDate
import kotlinx.datetime.LocalTime
import kotlinx.datetime.isoDayNumber
import kotlinx.datetime.minus
import kotlinx.datetime.plus

private const val FIXED_CALENDAR_WEEKS = 6

/**
 * 前橋市子育てイベント 月間カレンダー＆日別イベント一覧画面
 */
@Composable
fun CalendarScreen(
    uiState: KosodateUiState,
    onMonthChanged: (year: Int, month: Int) -> Unit,
    onSelectDate: (LocalDate) -> Unit,
    onSelectTag: (EventTag?) -> Unit,
    onEventClick: (CalendarEventItem) -> Unit,
    onRefreshEvents: () -> Unit,
    onOpenSettings: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val minMonthStart = uiState.minMonthStart
    val totalMonths = uiState.totalDisplayMonths
    val initialMonthOffset = remember(minMonthStart, totalMonths, uiState.currentYear, uiState.currentMonth) {
        ((uiState.currentYear - minMonthStart.year) * 12 +
            (uiState.currentMonth - minMonthStart.monthNumber))
            .coerceIn(0, (totalMonths - 1).coerceAtLeast(0))
    }
    val pagerState = rememberPagerState(
        initialPage = initialMonthOffset,
        pageCount = { totalMonths },
    )

    // スワイプによるページ確定時に ViewModel の表示年月を更新
    LaunchedEffect(pagerState.settledPage, minMonthStart) {
        val settledMonthStart = minMonthStart.plus(DatePeriod(months = pagerState.settledPage))
        if (
            settledMonthStart.year != uiState.currentYear ||
            settledMonthStart.monthNumber != uiState.currentMonth
        ) {
            onMonthChanged(settledMonthStart.year, settledMonthStart.monthNumber)
        }
    }

    // ViewModel 側の年月変更（例：日付直接選択や月跨ぎ復帰）を Pager へ同期
    LaunchedEffect(minMonthStart, totalMonths, uiState.currentYear, uiState.currentMonth) {
        val targetPage = ((uiState.currentYear - minMonthStart.year) * 12 +
            (uiState.currentMonth - minMonthStart.monthNumber))
            .coerceIn(0, (totalMonths - 1).coerceAtLeast(0))
        if (pagerState.currentPage != targetPage && !pagerState.isScrollInProgress) {
            pagerState.scrollToPage(targetPage)
        }
    }

    val displayedMonthStart = minMonthStart.plus(
        DatePeriod(months = pagerState.currentPage)
    )

    Column(
        modifier = modifier
            .fillMaxSize()
            .background(KosodateColors.Background)
    ) {
        CalendarHeaderSection(
            year = displayedMonthStart.year,
            month = displayedMonthStart.monthNumber,
            onOpenSettings = onOpenSettings,
        )

        TagFilterBar(
            selectedTag = uiState.selectedTag,
            onSelectTag = onSelectTag,
        )

        if (uiState.dataSourceMode != EventDataSourceMode.PRODUCTION) {
            val isSeed = uiState.dataSourceMode == EventDataSourceMode.SEED
            val bannerBg = if (isSeed) KosodateColors.SecondaryContainer else KosodateColors.PrimaryContainer
            val bannerFg = if (isSeed) KosodateColors.OnSecondaryContainer else KosodateColors.OnPrimaryContainer
            val bannerIcon = if (isSeed) Icons.Rounded.WarningAmber else Icons.Outlined.Code
            val bannerText = if (isSeed) {
                "テスト用シードデータを表示中（実データではありません）"
            } else {
                "検証データ（data-dev）を表示中"
            }
            Surface(
                color = bannerBg,
                modifier = Modifier.fillMaxWidth(),
            ) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 14.dp, vertical = 6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    Icon(
                        imageVector = bannerIcon,
                        contentDescription = null,
                        tint = bannerFg,
                        modifier = Modifier.size(15.dp),
                    )
                    Text(
                        text = bannerText,
                        fontSize = 12.sp,
                        lineHeight = 16.sp,
                        fontWeight = FontWeight.SemiBold,
                        color = bannerFg,
                    )
                }
            }
        }

        if (uiState.isLoading) {
            LinearProgressIndicator(
                modifier = Modifier.fillMaxWidth(),
                color = KosodateColors.Primary,
                trackColor = KosodateColors.PrimaryContainer,
            )
        }

        uiState.loadErrorMessage?.let { errorMsg ->
            Surface(
                color = Color(0xFFFDECEC),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 14.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Row(
                        modifier = Modifier.weight(1f),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        Icon(
                            imageVector = Icons.Rounded.WarningAmber,
                            contentDescription = null,
                            tint = KosodateColors.SundayRed,
                            modifier = Modifier.size(16.dp),
                        )
                        Text(
                            text = errorMsg,
                            fontSize = 12.sp,
                            lineHeight = 16.sp,
                            color = KosodateColors.SundayRed,
                        )
                    }
                    TextButton(
                        onClick = onRefreshEvents,
                        contentPadding = PaddingValues(horizontal = 8.dp, vertical = 4.dp),
                    ) {
                        Text(
                            text = "再読み込み",
                            fontSize = 12.sp,
                            lineHeight = 16.sp,
                            fontWeight = FontWeight.Bold,
                            color = KosodateColors.Primary,
                        )
                    }
                }
            }
        }

        uiState.staleCacheWarningMessage?.let { warningMsg ->
            val warningBg = Color(0xFFFFF8E1)
            val warningFg = Color(0xFF7D5A00)
            Surface(
                color = warningBg,
                modifier = Modifier.fillMaxWidth(),
            ) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 14.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Row(
                        modifier = Modifier.weight(1f),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        Icon(
                            imageVector = Icons.Rounded.WarningAmber,
                            contentDescription = null,
                            tint = warningFg,
                            modifier = Modifier.size(16.dp),
                        )
                        Text(
                            text = warningMsg,
                            fontSize = 12.sp,
                            lineHeight = 16.sp,
                            color = warningFg,
                        )
                    }
                    TextButton(
                        onClick = onRefreshEvents,
                        contentPadding = PaddingValues(horizontal = 8.dp, vertical = 4.dp),
                    ) {
                        Text(
                            text = "再試行",
                            fontSize = 12.sp,
                            lineHeight = 16.sp,
                            fontWeight = FontWeight.Bold,
                            color = warningFg,
                        )
                    }
                }
            }
        }

        val navBarBottomPadding = WindowInsets.navigationBars
            .asPaddingValues()
            .calculateBottomPadding()

        LazyColumn(
            modifier = Modifier.fillMaxSize(),
            contentPadding = PaddingValues(bottom = 28.dp + navBarBottomPadding),
        ) {
            item {
                HorizontalPager(
                    state = pagerState,
                    modifier = Modifier.fillMaxWidth(),
                ) { page ->
                    val pageMonthStart = minMonthStart.plus(DatePeriod(months = page))
                    MonthCalendarGrid(
                        year = pageMonthStart.year,
                        month = pageMonthStart.monthNumber,
                        today = uiState.today,
                        selectedDate = uiState.selectedDate,
                        eventsByDate = uiState.eventsByDate,
                        onSelectDate = onSelectDate,
                    )
                }
            }

            item {
                SelectedDateListHeader(
                    selectedDate = uiState.selectedDate,
                    eventCount = uiState.selectedDateEvents.size,
                    selectedTag = uiState.selectedTag,
                )
            }

            if (uiState.selectedDateEvents.isEmpty()) {
                item {
                    EmptyDayEventsPlaceholder(
                        selectedTag = uiState.selectedTag,
                        hasRegisteredChildren = uiState.children.isNotEmpty(),
                        onOpenSettings = onOpenSettings,
                    )
                }
            } else {
                items(
                    items = uiState.selectedDateEvents,
                    key = { it.event.id },
                ) { item ->
                    CalendarEventCard(
                        item = item,
                        onClick = { onEventClick(item) },
                    )
                }
            }
        }
    }
}

@Composable
private fun CalendarHeaderSection(
    year: Int,
    month: Int,
    onOpenSettings: () -> Unit,
) {
    Surface(
        color = KosodateColors.Surface,
        shadowElevation = 0.dp,
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .statusBarsPadding()
                .padding(horizontal = 16.dp, vertical = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Text(
                text = "${year}年 ${month}月",
                style = MaterialTheme.typography.titleLarge,
                fontWeight = FontWeight.Bold,
                color = KosodateColors.TextPrimary,
            )

            IconButton(
                onClick = onOpenSettings,
            ) {
                Icon(
                    imageVector = Icons.Default.Settings,
                    contentDescription = "設定",
                    tint = KosodateColors.TextPrimary,
                )
            }
        }
    }
}

/**
 * 5つの単一単語タグフィルタバー（すべて / 動く / 作る / 聴く / 見る / 話す）
 */
@Composable
private fun TagFilterBar(
    selectedTag: EventTag?,
    onSelectTag: (EventTag?) -> Unit,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .background(KosodateColors.Surface)
            .horizontalScroll(rememberScrollState())
            .padding(horizontal = 12.dp, vertical = 6.dp),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        FilterChip(
            selected = selectedTag == null,
            onClick = { onSelectTag(null) },
            label = {
                Text(
                    text = "すべて",
                    fontSize = 13.sp,
                    lineHeight = 16.sp,
                    fontWeight = if (selectedTag == null) FontWeight.Bold else FontWeight.Normal,
                )
            },
            colors = FilterChipDefaults.filterChipColors(
                selectedContainerColor = KosodateColors.Primary,
                selectedLabelColor = KosodateColors.OnPrimary,
            ),
        )

        EventTag.entries.forEach { tag ->
            val style = tag.visualStyle()
            val isSelected = selectedTag == tag
            FilterChip(
                selected = isSelected,
                onClick = { onSelectTag(tag) },
                leadingIcon = {
                    Icon(
                        imageVector = style.icon,
                        contentDescription = null,
                        modifier = Modifier.size(16.dp),
                    )
                },
                label = {
                    Text(
                        text = tag.label,
                        fontSize = 13.sp,
                        lineHeight = 16.sp,
                        fontWeight = if (isSelected) FontWeight.Bold else FontWeight.Medium,
                    )
                },
                colors = FilterChipDefaults.filterChipColors(
                    selectedContainerColor = style.accentColor,
                    selectedLabelColor = Color.White,
                    selectedLeadingIconColor = Color.White,
                    containerColor = style.containerColor.copy(alpha = 0.65f),
                    labelColor = style.accentColor,
                    iconColor = style.accentColor,
                ),
            )
        }
    }
    HorizontalDivider(color = KosodateColors.Divider)
}

/**
 * 月間カレンダーグリッド（日曜〜土曜の7列グリッド）
 * 各日付セルに「その日の対象イベント件数」および「『行く』緑ドット / 『興味あり』オレンジドット」を表示
 */
@Composable
private fun MonthCalendarGrid(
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

@Composable
private fun SelectedDateListHeader(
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
private fun EmptyDayEventsPlaceholder(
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
private fun CalendarEventCard(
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

                if (event.isAgeAmbiguous || item.matchedChildLabels.isEmpty()) {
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
