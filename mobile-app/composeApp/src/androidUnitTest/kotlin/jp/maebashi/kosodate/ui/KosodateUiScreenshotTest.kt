package jp.maebashi.kosodate.ui

import androidx.compose.ui.test.isDialog
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import com.github.takahirom.roborazzi.RoborazziOptions
import com.github.takahirom.roborazzi.captureRoboImage
import jp.maebashi.kosodate.data.MaebashiSeedDataSource
import jp.maebashi.kosodate.domain.model.CalendarEventItem
import jp.maebashi.kosodate.domain.model.ChildEvent
import jp.maebashi.kosodate.domain.model.ChildProfile
import jp.maebashi.kosodate.domain.model.EventDataSourceMode
import jp.maebashi.kosodate.domain.model.EventSyncState
import jp.maebashi.kosodate.domain.model.EventTag
import jp.maebashi.kosodate.domain.model.ParticipationStatus
import jp.maebashi.kosodate.domain.model.UserSettings
import jp.maebashi.kosodate.ui.calendar.CalendarScreen
import jp.maebashi.kosodate.ui.calendar.EventDetailSheet
import jp.maebashi.kosodate.ui.settings.ChildAndSettingsScreen
import jp.maebashi.kosodate.ui.theme.KosodateTheme
import jp.maebashi.kosodate.ui.viewmodel.KosodateUiState
import kotlinx.datetime.LocalDate
import kotlinx.datetime.LocalTime
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * 主要画面のビジュアルリグレッション検知（Roborazzi）テスト。
 * Pixel 6 相当の画面サイズ（412x915dp / 420dpi）＋日本語ロケールでレンダリングし、
 * PR 前後の UI 差分を自動検出して PR コメントへ貼り付けるために使用する。
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(
    sdk = [34],
    qualifiers = "ja-rJP-w412dp-h915dp-420dpi",
)
class KosodateUiScreenshotTest {

    @get:Rule
    val composeTestRule = createComposeRule()

    // Base と Head を同一ランナー上で比較するため、1文字の変更や 1dp のアイコンズレも確実に検知できるよう閾値は 0 に設定
    private val screenshotOptions = RoborazziOptions(
        compareOptions = RoborazziOptions.CompareOptions(
            changeThreshold = 0.0f,
        ),
    )

    private val fixedToday = LocalDate(2026, 12, 14)

    private val sampleChildren = listOf(
        ChildProfile(
            id = "child_1",
            label = "第一子",
            birthDate = LocalDate(2023, 10, 14),
            sortOrder = 0,
        ),
        ChildProfile(
            id = "child_2",
            label = "第二子",
            birthDate = LocalDate(2026, 4, 14),
            sortOrder = 1,
        ),
    )

    private val sampleEvents = listOf(
        CalendarEventItem(
            event = ChildEvent(
                id = "evt_1",
                dedupKey = "k:1",
                title = "ベビーマッサージとふれあい遊び",
                summary = "赤ちゃんとママ・パパのスキンシップを楽しむベビーマッサージ教室です。\n\n料金: 無料\n申込・受付: 自由参加",
                eventDate = LocalDate(2026, 12, 14),
                startTime = LocalTime(10, 30),
                endTime = LocalTime(11, 30),
                venueName = "前橋市子育てひろば",
                address = "前橋市本町二丁目12番1号 前橋プラザ元気21 3階",
                minAgeMonths = 2,
                maxAgeMonths = 11,
                isAgeAmbiguous = false,
                targetAgeRawText = "生後2ヶ月〜1歳未満",
                requiresReservation = false,
                tags = listOf(EventTag.MOVE, EventTag.TALK),
                primarySourceUrl = "https://kosodate-hiroba.jp/events/sample-1/",
            ),
            status = ParticipationStatus.GOING,
            matchedChildLabels = listOf("第二子"),
        ),
        CalendarEventItem(
            event = ChildEvent(
                id = "evt_2",
                dedupKey = "k:2",
                title = "まえばしこどもフェス2026",
                summary = "こども縁日やステージ発表、キッチンカーが集まる親子向けイベントです。",
                eventDate = LocalDate(2026, 12, 14),
                startTime = LocalTime(12, 0),
                endTime = LocalTime(17, 0),
                venueName = "前橋中央イベント広場",
                address = "前橋市千代田町二丁目8番21号",
                minAgeMonths = null,
                maxAgeMonths = null,
                isAgeAmbiguous = true,
                targetAgeRawText = "対象年齢表記なし",
                requiresReservation = null,
                tags = listOf(EventTag.TALK, EventTag.MOVE, EventTag.MAKE),
                primarySourceUrl = "https://www.igoo.info/events/event/7770/",
            ),
            status = ParticipationStatus.INTERESTED,
            matchedChildLabels = listOf("第一子", "第二子"),
        ),
        CalendarEventItem(
            event = ChildEvent(
                id = "evt_3",
                dedupKey = "k:3",
                title = "こどものじかんプラネタリウム",
                summary = "未就学児でも楽しめる冬の星座投影です。",
                eventDate = LocalDate(2026, 12, 18),
                startTime = LocalTime(14, 0),
                endTime = LocalTime(14, 40),
                venueName = "前橋市児童文化センター",
                address = "前橋市西片貝町五丁目8番地",
                minAgeMonths = 0,
                maxAgeMonths = 71,
                isAgeAmbiguous = false,
                targetAgeRawText = "0歳〜未就学児と保護者",
                requiresReservation = true,
                tags = listOf(EventTag.WATCH, EventTag.LISTEN),
                primarySourceUrl = "https://www.city.maebashi.gunma.jp/example/3.html",
            ),
            status = ParticipationStatus.UNSET,
            matchedChildLabels = listOf("第一子", "第二子"),
        ),
    )

    private fun baseUiState(
        children: List<ChildProfile> = sampleChildren,
        monthlyEvents: List<CalendarEventItem> = sampleEvents,
        syncState: EventSyncState = EventSyncState.Loaded(generatedAt = "2026-12-14T08:00:00+09:00"),
        isDebugMenuAvailable: Boolean = true,
        dataSourceMode: EventDataSourceMode = EventDataSourceMode.PRODUCTION,
    ) = KosodateUiState(
        today = fixedToday,
        currentYear = 2026,
        currentMonth = 12,
        selectedDate = fixedToday,
        children = children,
        settings = UserSettings(
            includeAmbiguousAge = true,
            pushEnabled = true,
            notifyHour = 19,
            notifyMinute = 0,
        ),
        monthlyEvents = monthlyEvents,
        syncState = syncState,
        isDebugMenuAvailable = isDebugMenuAvailable,
        dataSourceMode = dataSourceMode,
    )

    @Test
    fun calendarScreen_withChildren() {
        val state = baseUiState()
        composeTestRule.setContent {
            KosodateTheme {
                CalendarScreen(
                    uiState = state,
                    onMonthChanged = { _, _ -> },
                    onSelectDate = {},
                    onSelectTag = {},
                    onEventClick = {},
                    onRefreshEvents = {},
                    onOpenSettings = {},
                )
            }
        }
        composeTestRule.onRoot().captureRoboImage(
            filePath = "build/outputs/roborazzi/calendar_with_children.png",
            roborazziOptions = screenshotOptions,
        )
    }

    @Test
    fun calendarScreen_noChildren() {
        val eventsWithoutChildren = sampleEvents.map { it.copy(matchedChildLabels = emptyList()) }
        val state = baseUiState(
            children = emptyList(),
            monthlyEvents = eventsWithoutChildren,
        )
        composeTestRule.setContent {
            KosodateTheme {
                CalendarScreen(
                    uiState = state,
                    onMonthChanged = { _, _ -> },
                    onSelectDate = {},
                    onSelectTag = {},
                    onEventClick = {},
                    onRefreshEvents = {},
                    onOpenSettings = {},
                )
            }
        }
        composeTestRule.onRoot().captureRoboImage(
            filePath = "build/outputs/roborazzi/calendar_no_children.png",
            roborazziOptions = screenshotOptions,
        )
    }

    @Test
    fun calendarScreen_staleYellowBanner() {
        val state = baseUiState(
            syncState = EventSyncState.StaleCacheWarning(
                lastUpdatedDisplayText = "2026/12/14 08:00",
            ),
        )
        composeTestRule.setContent {
            KosodateTheme {
                CalendarScreen(
                    uiState = state,
                    onMonthChanged = { _, _ -> },
                    onSelectDate = {},
                    onSelectTag = {},
                    onEventClick = {},
                    onRefreshEvents = {},
                    onOpenSettings = {},
                )
            }
        }
        composeTestRule.onRoot().captureRoboImage(
            filePath = "build/outputs/roborazzi/calendar_stale_yellow_banner.png",
            roborazziOptions = screenshotOptions,
        )
    }

    @Test
    fun calendarScreen_errorRedBanner() {
        val state = baseUiState(
            monthlyEvents = emptyList(),
            syncState = EventSyncState.Error(
                message = "イベント情報を取得できませんでした。通信環境を確認して再読み込みしてください。",
            ),
        )
        composeTestRule.setContent {
            KosodateTheme {
                CalendarScreen(
                    uiState = state,
                    onMonthChanged = { _, _ -> },
                    onSelectDate = {},
                    onSelectTag = {},
                    onEventClick = {},
                    onRefreshEvents = {},
                    onOpenSettings = {},
                )
            }
        }
        composeTestRule.onRoot().captureRoboImage(
            filePath = "build/outputs/roborazzi/calendar_error_red_banner.png",
            roborazziOptions = screenshotOptions,
        )
    }

    @Test
    fun eventDetailSheet_standardEvent() {
        composeTestRule.setContent {
            KosodateTheme {
                EventDetailSheet(
                    item = sampleEvents.first(),
                    onDismiss = {},
                    onToggleStatus = { _, _ -> },
                    onOpenUrl = {},
                )
            }
        }
        composeTestRule.waitForIdle()
        composeTestRule.onNode(isDialog()).captureRoboImage(
            filePath = "build/outputs/roborazzi/event_detail_sheet.png",
            roborazziOptions = screenshotOptions,
        )
    }

    @Test
    fun eventDetailSheet_withSubSources() {
        val itemWithSubSources = sampleEvents.first().let { base ->
            base.copy(
                event = base.event.copy(
                    subSourceUrls = listOf(
                        "https://www.igoo.info/events/event/7770/",
                        "https://www.instagram.com/maebashi_jidoubunka_/",
                    ),
                ),
            )
        }
        composeTestRule.setContent {
            KosodateTheme {
                EventDetailSheet(
                    item = itemWithSubSources,
                    onDismiss = {},
                    onToggleStatus = { _, _ -> },
                    onOpenUrl = {},
                )
            }
        }
        composeTestRule.waitForIdle()
        composeTestRule.onNode(isDialog()).captureRoboImage(
            filePath = "build/outputs/roborazzi/event_detail_sheet_sub_sources.png",
            roborazziOptions = screenshotOptions,
        )
    }

    @Test
    fun eventDetailSheet_shakyoSalonWithInstagram() {
        val salonItem = CalendarEventItem(
            event = ChildEvent(
                id = "evt_shakyo_salon_1",
                dedupKey = "k:shakyo:1",
                title = "下川淵地区子育てサロン",
                summary = "地域の親子が気軽に集まっておしゃべりや遊びを楽しめる子育てサロンです。\n\n最新の開催状況は主催者のSNS・公式サイトや地域の公民館報等でご確認ください。",
                eventDate = LocalDate(2026, 12, 17),
                startTime = LocalTime(10, 0),
                endTime = LocalTime(11, 30),
                venueName = "下川淵公民館",
                address = "前橋市鶴光路町701番地",
                minAgeMonths = 0,
                maxAgeMonths = 35,
                isAgeAmbiguous = false,
                targetAgeRawText = "未就園児と保護者",
                requiresReservation = null,
                tags = listOf(EventTag.TALK),
                primarySourceUrl = "https://www.mae-shakyo.or.jp/kodomo/folder108/kosodate_salon.html",
                subSourceUrls = listOf("https://www.instagram.com/simokawafuchi_kosodatesalon/"),
            ),
            status = ParticipationStatus.UNSET,
            matchedChildLabels = listOf("第二子"),
        )
        composeTestRule.setContent {
            KosodateTheme {
                EventDetailSheet(
                    item = salonItem,
                    onDismiss = {},
                    onToggleStatus = { _, _ -> },
                    onOpenUrl = {},
                )
            }
        }
        composeTestRule.waitForIdle()
        composeTestRule.onNode(isDialog()).captureRoboImage(
            filePath = "build/outputs/roborazzi/event_detail_sheet_shakyo_salon.png",
            roborazziOptions = screenshotOptions,
        )
    }

    @Test
    fun eventDetailSheet_maxSummaryLength() {
        val maxSummaryEvent = MaebashiSeedDataSource
            .getSeedEvents(fixedToday)
            .first { it.id == "evt_debug_max_summary_length" }
        val item = CalendarEventItem(
            event = maxSummaryEvent,
            status = ParticipationStatus.INTERESTED,
            matchedChildLabels = listOf("第一子", "第二子"),
        )
        composeTestRule.setContent {
            KosodateTheme {
                EventDetailSheet(
                    item = item,
                    onDismiss = {},
                    onToggleStatus = { _, _ -> },
                    onOpenUrl = {},
                )
            }
        }
        composeTestRule.waitForIdle()
        composeTestRule.onNode(isDialog()).captureRoboImage(
            filePath = "build/outputs/roborazzi/event_detail_sheet_max_summary.png",
            roborazziOptions = screenshotOptions,
        )
    }

    @Test
    fun eventDetailSheet_onlineVenueNonMappable() {
        val onlineItem = CalendarEventItem(
            event = ChildEvent(
                id = "evt_online_1",
                dedupKey = "k:online:1",
                title = "オンライン離乳食相談会",
                summary = "ご自宅から参加できる離乳食の相談会です。",
                eventDate = LocalDate(2026, 12, 18),
                startTime = LocalTime(10, 0),
                endTime = LocalTime(11, 0),
                venueName = "オンライン",
                address = null,
                minAgeMonths = 5,
                maxAgeMonths = 15,
                isAgeAmbiguous = false,
                targetAgeRawText = "5か月〜1歳3か月",
                requiresReservation = true,
                tags = listOf(EventTag.TALK),
                primarySourceUrl = "https://www.city.maebashi.gunma.jp/kosodate_kyoiku/example.html",
            ),
            status = ParticipationStatus.UNSET,
            matchedChildLabels = listOf("第二子"),
        )
        composeTestRule.setContent {
            KosodateTheme {
                EventDetailSheet(
                    item = onlineItem,
                    onDismiss = {},
                    onToggleStatus = { _, _ -> },
                    onOpenUrl = {},
                )
            }
        }
        composeTestRule.waitForIdle()
        composeTestRule.onNode(isDialog()).captureRoboImage(
            filePath = "build/outputs/roborazzi/event_detail_sheet_online_venue.png",
            roborazziOptions = screenshotOptions,
        )
    }

    @Test
    fun settingsScreen_overview() {
        val state = baseUiState()
        composeTestRule.setContent {
            KosodateTheme {
                ChildAndSettingsScreen(
                    uiState = state,
                    onBackToCalendar = {},
                    onSaveChild = { _, _, _, _ -> },
                    onDeleteChild = {},
                    onClearValidationMessage = {},
                    onToggleIncludeAmbiguousAge = {},
                    onTogglePushEnabled = {},
                    onUpdateNotificationTime = { _, _ -> },
                    onSelectDataSourceMode = {},
                    onForceRefreshEvents = {},
                )
            }
        }
        composeTestRule.onRoot().captureRoboImage(
            filePath = "build/outputs/roborazzi/settings_overview.png",
            roborazziOptions = screenshotOptions,
        )
    }

    @Test
    fun settingsScreen_editChildForm() {
        val state = baseUiState()
        composeTestRule.setContent {
            KosodateTheme {
                ChildAndSettingsScreen(
                    uiState = state,
                    onBackToCalendar = {},
                    onSaveChild = { _, _, _, _ -> },
                    onDeleteChild = {},
                    onClearValidationMessage = {},
                    onToggleIncludeAmbiguousAge = {},
                    onTogglePushEnabled = {},
                    onUpdateNotificationTime = { _, _ -> },
                    onSelectDataSourceMode = {},
                    onForceRefreshEvents = {},
                )
            }
        }
        composeTestRule.onNodeWithText("第一子").performClick()
        composeTestRule.waitForIdle()
        composeTestRule.onRoot().captureRoboImage(
            filePath = "build/outputs/roborazzi/settings_edit_child_form.png",
            roborazziOptions = screenshotOptions,
        )
    }
}
