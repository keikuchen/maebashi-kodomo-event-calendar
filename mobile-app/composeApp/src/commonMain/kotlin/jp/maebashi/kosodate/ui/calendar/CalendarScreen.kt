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

internal const val FIXED_CALENDAR_WEEKS = 6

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
