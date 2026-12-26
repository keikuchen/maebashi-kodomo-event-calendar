package jp.maebashi.kosodate.ui

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import jp.maebashi.kosodate.domain.repository.ExternalUrlLauncher
import jp.maebashi.kosodate.domain.repository.KosodateRepository
import jp.maebashi.kosodate.platform.PlatformForegroundObserver
import jp.maebashi.kosodate.platform.PlatformSwipeBackContainer
import jp.maebashi.kosodate.ui.calendar.CalendarScreen
import jp.maebashi.kosodate.ui.calendar.EventDetailSheet
import jp.maebashi.kosodate.ui.settings.ChildAndSettingsScreen
import jp.maebashi.kosodate.ui.theme.KosodateColors
import jp.maebashi.kosodate.ui.theme.KosodateTheme
import jp.maebashi.kosodate.ui.viewmodel.KosodateViewModel

private enum class AppDestination {
    CALENDAR,
    SETTINGS,
}

/**
 * 前橋市子育てイベントカレンダー ルート Composable（ViewModel渡し）
 */
@Composable
fun MaebashiKosodateApp(
    viewModel: KosodateViewModel,
    modifier: Modifier = Modifier,
    pendingNotificationEventId: String? = null,
    onConsumeNotificationEvent: () -> Unit = {},
) {
    val uiState by viewModel.uiState.collectAsState()
    var currentDestination by remember { mutableStateOf(AppDestination.CALENDAR) }

    PlatformForegroundObserver(onForeground = viewModel::onAppForegrounded)

    LaunchedEffect(pendingNotificationEventId) {
        if (!pendingNotificationEventId.isNullOrBlank()) {
            currentDestination = AppDestination.CALENDAR
            viewModel.openEventById(pendingNotificationEventId)
            onConsumeNotificationEvent()
        }
    }

    KosodateTheme {
        Surface(
            modifier = modifier.fillMaxSize(),
            color = KosodateColors.Background,
        ) {
            Box(modifier = Modifier.fillMaxSize()) {
                CalendarScreen(
                    uiState = uiState,
                    onMonthChanged = viewModel::selectMonth,
                    onSelectDate = viewModel::selectDate,
                    onSelectTag = viewModel::selectTag,
                    onEventClick = viewModel::openEventDetail,
                    onRefreshEvents = viewModel::refreshEvents,
                    onOpenSettings = {
                        viewModel.clearValidationMessage()
                        currentDestination = AppDestination.SETTINGS
                    },
                )

                if (currentDestination == AppDestination.CALENDAR) {
                    uiState.selectedEventForSheet?.let { detailItem ->
                        EventDetailSheet(
                            item = detailItem,
                            onDismiss = viewModel::closeEventDetail,
                            onToggleStatus = viewModel::toggleEventStatus,
                            onOpenUrl = viewModel::openEventUrl,
                            onOpenMap = viewModel::openEventMap,
                        )
                    }
                }

                val backToCalendar: () -> Unit = {
                    viewModel.clearValidationMessage()
                    currentDestination = AppDestination.CALENDAR
                }
                PlatformSwipeBackContainer(
                    visible = currentDestination == AppDestination.SETTINGS,
                    onBack = backToCalendar,
                ) {
                    ChildAndSettingsScreen(
                        uiState = uiState,
                        onBackToCalendar = backToCalendar,
                        onSaveChild = viewModel::saveChildProfile,
                        onDeleteChild = viewModel::deleteChildProfile,
                        onClearValidationMessage = viewModel::clearValidationMessage,
                        onToggleIncludeAmbiguousAge = viewModel::setIncludeAmbiguousAge,
                        onTogglePushEnabled = viewModel::setPushEnabled,
                        onUpdateNotificationTime = viewModel::updateNotificationTime,
                        onSelectDataSourceMode = viewModel::setDataSourceMode,
                        onForceRefreshEvents = viewModel::refreshEvents,
                    )
                }
            }
        }
    }
}

/**
 * リポジトリとURLランチャーから直接起動するオーバーロード
 */
@Composable
fun MaebashiKosodateApp(
    repository: KosodateRepository,
    urlLauncher: ExternalUrlLauncher,
    modifier: Modifier = Modifier,
    pendingNotificationEventId: String? = null,
    onConsumeNotificationEvent: () -> Unit = {},
) {
    val viewModel = remember(repository, urlLauncher) {
        KosodateViewModel(
            repository = repository,
            urlLauncher = urlLauncher,
        )
    }
    MaebashiKosodateApp(
        viewModel = viewModel,
        modifier = modifier,
        pendingNotificationEventId = pendingNotificationEventId,
        onConsumeNotificationEvent = onConsumeNotificationEvent,
    )
}
