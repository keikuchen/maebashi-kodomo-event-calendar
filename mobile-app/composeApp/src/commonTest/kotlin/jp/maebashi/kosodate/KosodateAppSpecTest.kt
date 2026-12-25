package jp.maebashi.kosodate

import jp.maebashi.kosodate.data.CachedEventsSnapshot
import jp.maebashi.kosodate.data.EventCacheStorage
import jp.maebashi.kosodate.data.EventRemoteDataSource
import jp.maebashi.kosodate.data.EventsFeedResponse
import jp.maebashi.kosodate.data.KosodateRepositoryImpl
import jp.maebashi.kosodate.data.MaebashiSeedDataSource
import jp.maebashi.kosodate.data.PersistedUserState
import jp.maebashi.kosodate.data.UserStateCodec
import jp.maebashi.kosodate.data.UserStateStorage
import jp.maebashi.kosodate.domain.model.ChildEvent
import jp.maebashi.kosodate.domain.model.ChildProfile
import jp.maebashi.kosodate.domain.model.EventDataSourceMode
import jp.maebashi.kosodate.domain.model.EventSyncState
import jp.maebashi.kosodate.domain.model.EventTag
import jp.maebashi.kosodate.domain.model.ParticipationStatus
import jp.maebashi.kosodate.domain.model.UserSettings
import jp.maebashi.kosodate.domain.repository.LocalNotificationScheduler
import jp.maebashi.kosodate.domain.usecase.AgeFilterEngine
import jp.maebashi.kosodate.domain.usecase.NotificationPlanner
import jp.maebashi.kosodate.platform.buildCalendarExportPayload
import jp.maebashi.kosodate.ui.calendar.buildEventExternalLinks
import jp.maebashi.kosodate.ui.calendar.buildEventWebSearchQuery
import jp.maebashi.kosodate.ui.calendar.buildEventWebSearchUrl
import jp.maebashi.kosodate.ui.viewmodel.KosodateViewModel
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.runTest
import kotlinx.datetime.Instant
import kotlinx.datetime.LocalDate
import kotlinx.datetime.LocalTime
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertNotNull
import kotlin.test.assertTrue

/**
 * テスト用のモックローカル通知スケジューラ
 */
private class RecordingNotificationScheduler : LocalNotificationScheduler {
    data class ScheduledCall(
        val event: ChildEvent,
        val status: ParticipationStatus,
        val matchedChildLabels: List<String>,
        val notifyHour: Int,
        val notifyMinute: Int,
        val today: LocalDate,
    )

    val activeNotifications = mutableMapOf<String, ScheduledCall>()
    val scheduleHistory = mutableListOf<ScheduledCall>()
    val cancelledEventIds = mutableListOf<String>()
    var cancelAllCallCount: Int = 0

    override fun scheduleDayBeforeNotification(
        event: ChildEvent,
        status: ParticipationStatus,
        matchedChildLabels: List<String>,
        notifyHour: Int,
        notifyMinute: Int,
        today: LocalDate,
    ) {
        val call = ScheduledCall(
            event = event,
            status = status,
            matchedChildLabels = matchedChildLabels,
            notifyHour = notifyHour,
            notifyMinute = notifyMinute,
            today = today,
        )
        activeNotifications[event.id] = call
        scheduleHistory.add(call)
    }

    override fun cancelNotification(eventId: String) {
        activeNotifications.remove(eventId)
        cancelledEventIds.add(eventId)
    }

    override fun cancelAllNotifications() {
        activeNotifications.clear()
        cancelAllCallCount += 1
    }
}

/**
 * 前橋市子育てイベントカレンダー KMP 共通単体テストスイート
 * - 仕様①: 前日プッシュ通知の厳格な対象制限（GOING / INTERESTED のみ通知、UNSET / NOT_GOING は通知しない）
 * - 仕様②: 子どもの最大6文字ラベル＆デフォルト値（「第一子」「第二子」「第三子」…）
 * - 仕様③: 複数子どもの開催日時点月齢マッチング＆対象年齢不明確イベントON/OFF
 * - 仕様④: 5つの単一単語タグ (`動く`, `作る`, `聴く`, `見る`, `話す`) の検証とタグ別フィルタリング
 */
class KosodateAppSpecTest {

    private val testToday = LocalDate(2026, 11, 15)
    private val testTomorrow = LocalDate(2026, 11, 16)
    // 2026-11-15 10:00 JST (= 2026-11-15T01:00:00Z): 19:00 前日通知時刻より前の安定したテスト基準時刻
    private val testTodayMorningJst = Instant.parse("2026-11-15T01:00:00Z")

    // =========================================================================
    // 仕様①: 前日プッシュ通知の厳格な対象制限
    // =========================================================================

    @Test
    fun spec1_unsetAndNotGoingNeverScheduleNotification() = runTest {
        val scheduler = RecordingNotificationScheduler()
        val sampleEvent = ChildEvent(
            id = "evt_tomorrow_test",
            dedupKey = "test:2026-11-16:おはなし会",
            title = "11月のおはなし会",
            eventDate = testTomorrow,
            startTime = LocalTime(10, 30),
            endTime = LocalTime(11, 15),
            venueName = "前橋市児童文化センター",
            minAgeMonths = 0,
            maxAgeMonths = 71,
            isAgeAmbiguous = false,
            tags = listOf(EventTag.LISTEN),
            primarySourceUrl = "https://www.city.maebashi.gunma.jp/",
        )
        val repository = KosodateRepositoryImpl(
            notificationScheduler = scheduler,
            initialEvents = listOf(sampleEvent),
            initialChildren = listOf(
                ChildProfile(id = "c1", label = "第一子", birthDate = LocalDate(2024, 5, 1))
            ),
            initialSettings = UserSettings(pushEnabled = true),
            todayProvider = { testToday },
            nowProvider = { testTodayMorningJst },
        )

        // UNSET および NOT_GOING の shouldNotifyDayBefore フラグ自体も false であること
        assertFalse(ParticipationStatus.UNSET.shouldNotifyDayBefore)
        assertFalse(ParticipationStatus.NOT_GOING.shouldNotifyDayBefore)
        assertTrue(ParticipationStatus.GOING.shouldNotifyDayBefore)
        assertTrue(ParticipationStatus.INTERESTED.shouldNotifyDayBefore)

        // UNSET に設定 -> スケジュールされず cancelNotification が呼ばれること
        repository.updateEventStatus(sampleEvent.id, ParticipationStatus.UNSET, testToday)
        assertTrue(scheduler.activeNotifications.isEmpty())
        assertTrue(scheduler.scheduleHistory.isEmpty())
        assertTrue(scheduler.cancelledEventIds.contains(sampleEvent.id))

        // NOT_GOING に設定 -> スケジュールされず cancelNotification が呼ばれること
        scheduler.cancelledEventIds.clear()
        repository.updateEventStatus(sampleEvent.id, ParticipationStatus.NOT_GOING, testToday)
        assertTrue(scheduler.activeNotifications.isEmpty())
        assertTrue(scheduler.scheduleHistory.isEmpty())
        assertTrue(scheduler.cancelledEventIds.contains(sampleEvent.id))
    }

    @Test
    fun spec1_goingAndInterestedScheduleAndRevertingCancelsImmediately() = runTest {
        val scheduler = RecordingNotificationScheduler()
        val eventA = ChildEvent(
            id = "evt_a",
            dedupKey = "test:2026-11-16:リトミック",
            title = "わくわくリトミック",
            eventDate = testTomorrow,
            startTime = LocalTime(10, 0),
            endTime = LocalTime(11, 0),
            venueName = "前橋すくすくこども館",
            minAgeMonths = 0,
            maxAgeMonths = 71,
            tags = listOf(EventTag.MOVE, EventTag.LISTEN),
            primarySourceUrl = "https://example.org/a",
        )
        val eventB = ChildEvent(
            id = "evt_b",
            dedupKey = "test:2026-11-16:工作",
            title = "おやこ工作",
            eventDate = testTomorrow,
            startTime = LocalTime(14, 0),
            endTime = LocalTime(15, 0),
            venueName = "日吉児童館",
            minAgeMonths = 0,
            maxAgeMonths = 71,
            tags = listOf(EventTag.MAKE),
            primarySourceUrl = "https://example.org/b",
        )

        val repository = KosodateRepositoryImpl(
            notificationScheduler = scheduler,
            initialEvents = listOf(eventA, eventB),
            initialChildren = listOf(
                ChildProfile(id = "c1", label = "第一子", birthDate = LocalDate(2024, 5, 1))
            ),
            initialSettings = UserSettings(pushEnabled = true, notifyHour = 19, notifyMinute = 0),
            todayProvider = { testToday },
            nowProvider = { testTodayMorningJst },
        )

        // 1. GOING に変更 -> scheduleDayBeforeNotification が呼ばれること
        repository.updateEventStatus(eventA.id, ParticipationStatus.GOING, testToday)
        val scheduledA = scheduler.activeNotifications[eventA.id]
        assertNotNull(scheduledA)
        assertEquals(ParticipationStatus.GOING, scheduledA.status)
        assertEquals(listOf("第一子"), scheduledA.matchedChildLabels)

        // 2. INTERESTED に変更 -> scheduleDayBeforeNotification が呼ばれること
        repository.updateEventStatus(eventB.id, ParticipationStatus.INTERESTED, testToday)
        val scheduledB = scheduler.activeNotifications[eventB.id]
        assertNotNull(scheduledB)
        assertEquals(ParticipationStatus.INTERESTED, scheduledB.status)

        // 3. eventA を UNSET に戻した瞬間に cancelNotification(eventA.id) が呼ばれること
        scheduler.cancelledEventIds.clear()
        repository.updateEventStatus(eventA.id, ParticipationStatus.UNSET, testToday)
        assertFalse(scheduler.activeNotifications.containsKey(eventA.id))
        assertTrue(scheduler.cancelledEventIds.contains(eventA.id))
        // eventB は引き続きアクティブ
        assertTrue(scheduler.activeNotifications.containsKey(eventB.id))

        // 4. eventB を NOT_GOING に変更した瞬間に cancelNotification(eventB.id) が呼ばれること
        scheduler.cancelledEventIds.clear()
        repository.updateEventStatus(eventB.id, ParticipationStatus.NOT_GOING, testToday)
        assertFalse(scheduler.activeNotifications.containsKey(eventB.id))
        assertTrue(scheduler.cancelledEventIds.contains(eventB.id))
    }

    @Test
    fun spec1_pushEnabledToggleCancelsAllAndReschedulesOnlyGoingAndInterested() = runTest {
        val scheduler = RecordingNotificationScheduler()
        val evGoing = ChildEvent(
            id = "evt_going",
            dedupKey = "k1",
            title = "行くイベント",
            eventDate = testTomorrow,
            venueName = "前橋市子育てひろば",
            tags = listOf(EventTag.TALK),
            primarySourceUrl = "https://example.org/1",
        )
        val evInterested = ChildEvent(
            id = "evt_interested",
            dedupKey = "k2",
            title = "興味ありイベント",
            eventDate = testTomorrow,
            venueName = "前橋市児童文化センター",
            tags = listOf(EventTag.WATCH),
            primarySourceUrl = "https://example.org/2",
        )
        val evNotGoing = ChildEvent(
            id = "evt_not_going",
            dedupKey = "k3",
            title = "行かないイベント",
            eventDate = testTomorrow,
            venueName = "朝倉児童館",
            tags = listOf(EventTag.MAKE),
            primarySourceUrl = "https://example.org/3",
        )
        val evUnset = ChildEvent(
            id = "evt_unset",
            dedupKey = "k4",
            title = "未設定イベント",
            eventDate = testTomorrow,
            venueName = "大友児童館",
            tags = listOf(EventTag.MOVE),
            primarySourceUrl = "https://example.org/4",
        )

        val repository = KosodateRepositoryImpl(
            notificationScheduler = scheduler,
            initialEvents = listOf(evGoing, evInterested, evNotGoing, evUnset),
            initialChildren = emptyList(),
            initialSettings = UserSettings(pushEnabled = true, notifyHour = 19, notifyMinute = 0),
            todayProvider = { testToday },
            nowProvider = { testTodayMorningJst },
        )

        repository.updateEventStatus(evGoing.id, ParticipationStatus.GOING, testToday)
        repository.updateEventStatus(evInterested.id, ParticipationStatus.INTERESTED, testToday)
        repository.updateEventStatus(evNotGoing.id, ParticipationStatus.NOT_GOING, testToday)
        assertEquals(setOf("evt_going", "evt_interested"), scheduler.activeNotifications.keys)

        // pushEnabled = false に変更 -> cancelAllNotifications() が呼ばれアクティブ通知が空になること
        repository.updateSettings(UserSettings(pushEnabled = false, notifyHour = 19, notifyMinute = 0))
        assertEquals(1, scheduler.cancelAllCallCount)
        assertTrue(scheduler.activeNotifications.isEmpty())

        // 再度 pushEnabled = true に変更 -> GOING と INTERESTED の2件のみ再予約されること
        repository.updateSettings(UserSettings(pushEnabled = true, notifyHour = 20, notifyMinute = 0))
        assertEquals(setOf("evt_going", "evt_interested"), scheduler.activeNotifications.keys)
        assertEquals(20, scheduler.activeNotifications["evt_going"]?.notifyHour)
        assertEquals(20, scheduler.activeNotifications["evt_interested"]?.notifyHour)

        // NotificationPlanner.buildTomorrowNotificationPayloads でも GOING / INTERESTED のみ返ること
        val items = repository.observeFilteredEvents(testTomorrow.year, testTomorrow.monthNumber).first()
        val payloads = NotificationPlanner.buildTomorrowNotificationPayloads(
            events = items,
            settings = repository.settingsFlow.value,
            today = testToday,
        )
        assertEquals(listOf("evt_going", "evt_interested"), payloads.map { it.eventId })
    }

    // =========================================================================
    // 仕様②: 子どもの最大6文字ラベル＆デフォルト値
    // =========================================================================

    @Test
    fun spec2_defaultLabelsAndMaxSixCharsValidation() {
        // デフォルトラベル検証
        assertEquals("第一子", ChildProfile.defaultLabelForOrder(1))
        assertEquals("第二子", ChildProfile.defaultLabelForOrder(2))
        assertEquals("第三子", ChildProfile.defaultLabelForOrder(3))

        // 6文字以内のラベルは生成成功すること
        val validLabels = listOf("第一子", "長男", "たろうくん", "あいうえおか")
        for (label in validLabels) {
            val child = ChildProfile(
                id = "id_$label",
                label = label,
                birthDate = LocalDate(2024, 4, 1),
            )
            assertEquals(label, child.label)
        }

        // 7文字以上または空文字・空白のみは IllegalArgumentException がスローされること
        val invalidLabels = listOf("あいうえおかき", "1234567", "たろうくん7文字", "", "   ")
        for (badLabel in invalidLabels) {
            assertFailsWith<IllegalArgumentException>("Expected IllegalArgumentException for '$badLabel'") {
                ChildProfile(
                    id = "bad",
                    label = badLabel,
                    birthDate = LocalDate(2024, 4, 1),
                )
            }
        }
    }

    // =========================================================================
    // 仕様③: 複数子どもの開催日時点月齢マッチング＆年齢不明確ON/OFF
    // =========================================================================

    @Test
    fun spec3_siblingAgeMatchingAtEventDateAndAmbiguousToggle() = runTest {
        val eventDate = LocalDate(2026, 11, 20)
        // 第一子: 3歳0ヶ月 (36ヶ月)、第二子: 0歳6ヶ月 (6ヶ月)
        val children = listOf(
            ChildProfile(
                id = "c1",
                label = "第一子",
                birthDate = LocalDate(2023, 11, 20),
                sortOrder = 0,
            ),
            ChildProfile(
                id = "c2",
                label = "第二子",
                birthDate = LocalDate(2026, 5, 20),
                sortOrder = 1,
            ),
        )

        assertEquals(36, AgeFilterEngine.calculateAgeMonthsAtDate(children[0].birthDate, eventDate))
        assertEquals(6, AgeFilterEngine.calculateAgeMonthsAtDate(children[1].birthDate, eventDate))

        // 0〜35ヶ月向けイベント -> ["第二子"] のみ
        val toddlerEvent = ChildEvent(
            id = "evt_0_35",
            dedupKey = "k_0_35",
            title = "0〜2歳児おやこのひろば",
            eventDate = eventDate,
            venueName = "前橋市立第二保育所",
            minAgeMonths = 0,
            maxAgeMonths = 35,
            isAgeAmbiguous = false,
            tags = listOf(EventTag.MAKE),
            primarySourceUrl = "https://example.org/toddler",
        )
        // 0〜71ヶ月向けイベント -> ["第一子", "第二子"] 両方
        val allPreschoolEvent = ChildEvent(
            id = "evt_0_71",
            dedupKey = "k_0_71",
            title = "未就学児プラネタリウム",
            eventDate = eventDate,
            venueName = "前橋市児童文化センター",
            minAgeMonths = 0,
            maxAgeMonths = 71,
            isAgeAmbiguous = false,
            tags = listOf(EventTag.WATCH),
            primarySourceUrl = "https://example.org/preschool",
        )
        // 年齢不明確イベント (isAgeAmbiguous = true)
        val ambiguousEvent = ChildEvent(
            id = "evt_ambiguous",
            dedupKey = "k_amb",
            title = "まえばし親子マルシェ",
            eventDate = eventDate,
            venueName = "前橋中央イベント広場",
            minAgeMonths = null,
            maxAgeMonths = null,
            isAgeAmbiguous = true,
            tags = listOf(EventTag.TALK),
            primarySourceUrl = "https://example.org/amb",
        )

        val repository = KosodateRepositoryImpl(
            initialEvents = listOf(toddlerEvent, allPreschoolEvent, ambiguousEvent),
            initialChildren = children,
            initialSettings = UserSettings(includeAmbiguousAge = true),
            todayProvider = { eventDate },
        )

        // includeAmbiguousAge = true のとき: 3件すべて取得され、ラベルが正しく付与されること
        val itemsWithAmbiguous = repository.observeFilteredEvents(2026, 11).first()
        assertEquals(3, itemsWithAmbiguous.size)
        val mapWithAmb = itemsWithAmbiguous.associateBy { it.event.id }
        assertEquals(listOf("第二子"), mapWithAmb["evt_0_35"]?.matchedChildLabels)
        assertEquals(listOf("第一子", "第二子"), mapWithAmb["evt_0_71"]?.matchedChildLabels)
        assertTrue(mapWithAmb.containsKey("evt_ambiguous"))

        // includeAmbiguousAge = false に変更したとき: ambiguousEvent が除外されること
        repository.updateSettings(UserSettings(includeAmbiguousAge = false))
        val itemsWithoutAmbiguous = repository.observeFilteredEvents(2026, 11).first()
        assertEquals(2, itemsWithoutAmbiguous.size)
        assertFalse(itemsWithoutAmbiguous.any { it.event.id == "evt_ambiguous" })
    }

    // =========================================================================
    // 仕様④: 5つの単一単語タグ (`動く`, `作る`, `聴く`, `見る`, `話す`)
    // =========================================================================

    @Test
    fun spec4_fiveSingleWordTagsAndTagFiltering() = runTest {
        val allowedLabels = setOf("動く", "作る", "聴く", "見る", "話す")
        assertEquals(allowedLabels, EventTag.entries.map { it.label }.toSet())

        val refDate = LocalDate(2026, 11, 10)
        val seedEvents = MaebashiSeedDataSource.getSeedEvents(refDate)
        assertTrue(seedEvents.isNotEmpty())

        // 全シードイベントが5つの単一単語タグのいずれかを持ち、空リストや中黒（・）を含まないこと
        for (ev in seedEvents) {
            assertTrue(ev.tags.isNotEmpty(), "Event '${ev.title}' must have at least 1 tag")
            for (tag in ev.tags) {
                assertTrue(tag.label in allowedLabels)
                assertFalse(tag.label.contains("・"))
            }
        }

        val repository = KosodateRepositoryImpl(
            initialEvents = seedEvents,
            initialChildren = emptyList(),
            initialSettings = UserSettings(includeAmbiguousAge = true),
            todayProvider = { refDate },
        )

        val allItems = repository.observeFilteredEvents(refDate.year, refDate.monthNumber, null).first()
        assertEquals(seedEvents.size, allItems.size)

        // 5つのタグそれぞれでフィルタリングが正しく機能すること
        for (tag in EventTag.entries) {
            val filtered = repository.observeFilteredEvents(refDate.year, refDate.monthNumber, tag).first()
            assertTrue(filtered.isNotEmpty(), "Expected at least 1 seed event for tag ${tag.label}")
            assertTrue(filtered.all { item -> tag in item.event.tags })
        }
    }

    // =========================================================================
    // 仕様⑤: 本番 (Release) 構成での検証データ・シード完全遮断＆通信失敗時の非フォールバック
    // =========================================================================

    @Test
    fun spec5_releaseConfigNeverExposesDevOrSeedDataEvenOnNetworkFailure() = runTest {
        val failingRemote = object : EventRemoteDataSource {
            override suspend fun fetchEvents(): Result<EventsFeedResponse> =
                Result.failure(RuntimeException("Network offline"))
        }

        // Release 構成: devRemoteDataSource = null, debugSeedProvider = null
        // 仮に初期モードとして DEV_BRANCH が渡されても強制的に PRODUCTION に固定されること
        val releaseRepo = KosodateRepositoryImpl(
            remoteDataSource = failingRemote,
            devRemoteDataSource = null,
            debugSeedProvider = null,
            initialDataSourceMode = EventDataSourceMode.DEV_BRANCH,
            todayProvider = { testToday },
        )

        assertFalse(releaseRepo.isDebugMenuAvailable)
        assertEquals(EventDataSourceMode.PRODUCTION, releaseRepo.dataSourceModeFlow.first())

        // 通信失敗時もシードデータへフォールバックせず、空一覧＆Error状態になること
        releaseRepo.refreshEvents()
        assertTrue(releaseRepo.allEventsFlow.first().isEmpty())
        assertTrue(releaseRepo.syncStateFlow.first() is EventSyncState.Error)

        // Release 構成で DEV_BRANCH / SEED を指定しても完全に無視されること
        releaseRepo.setDataSourceMode(EventDataSourceMode.DEV_BRANCH)
        assertEquals(EventDataSourceMode.PRODUCTION, releaseRepo.dataSourceModeFlow.first())
        assertTrue(releaseRepo.allEventsFlow.first().isEmpty())

        releaseRepo.setDataSourceMode(EventDataSourceMode.SEED)
        assertEquals(EventDataSourceMode.PRODUCTION, releaseRepo.dataSourceModeFlow.first())
        assertTrue(releaseRepo.allEventsFlow.first().isEmpty())
    }

    // =========================================================================
    // 仕様⑥: Debug 構成ではデフォルト data-dev、切替で data-dev ⇄ data ⇄ シードへ安全切替
    // =========================================================================

    @Test
    fun spec6_debugConfigDefaultsToDevAndSwitchesProdAndSeedCleanly() = runTest {
        val prodEvent = ChildEvent(
            id = "prod_real_event_1",
            dedupKey = "prod:2026-11-15:本番イベント",
            title = "前橋市 本番実イベント",
            eventDate = testToday,
            venueName = "前橋市子育てひろば",
            tags = listOf(EventTag.TALK),
            primarySourceUrl = "https://kosodate-hiroba.jp/",
        )
        val devEvent = ChildEvent(
            id = "dev_real_event_1",
            dedupKey = "dev:2026-11-15:検証イベント",
            title = "前橋市 data-dev 検証イベント",
            eventDate = testToday,
            venueName = "前橋中央イベント広場",
            tags = listOf(EventTag.MOVE),
            primarySourceUrl = "https://www.igoo.info/events/event/7770/",
        )
        val prodRemote = object : EventRemoteDataSource {
            override suspend fun fetchEvents(): Result<EventsFeedResponse> =
                Result.success(EventsFeedResponse(generatedAt = "prod", events = listOf(prodEvent)))
        }
        val devRemote = object : EventRemoteDataSource {
            override suspend fun fetchEvents(): Result<EventsFeedResponse> =
                Result.success(EventsFeedResponse(generatedAt = "dev", events = listOf(devEvent)))
        }

        val debugRepo = KosodateRepositoryImpl(
            remoteDataSource = prodRemote,
            devRemoteDataSource = devRemote,
            debugSeedProvider = { today -> MaebashiSeedDataSource.getSeedEvents(today) },
            todayProvider = { testToday },
        )

        assertTrue(debugRepo.isDebugMenuAvailable)
        assertEquals(EventDataSourceMode.DEV_BRANCH, debugRepo.dataSourceModeFlow.first())

        debugRepo.refreshEvents()
        assertEquals(listOf(devEvent), debugRepo.allEventsFlow.first())

        // 本番データ（data）へ切替
        debugRepo.setDataSourceMode(EventDataSourceMode.PRODUCTION)
        assertEquals(EventDataSourceMode.PRODUCTION, debugRepo.dataSourceModeFlow.first())
        assertEquals(listOf(prodEvent), debugRepo.allEventsFlow.first())

        // テスト用シードデータへ切替
        debugRepo.setDataSourceMode(EventDataSourceMode.SEED)
        assertEquals(EventDataSourceMode.SEED, debugRepo.dataSourceModeFlow.first())
        assertTrue(debugRepo.allEventsFlow.first().size > 1)
        assertFalse(debugRepo.allEventsFlow.first().any { it.id == prodEvent.id || it.id == devEvent.id })

        // 検証データ（data-dev）へ戻す
        debugRepo.setDataSourceMode(EventDataSourceMode.DEV_BRANCH)
        assertEquals(EventDataSourceMode.DEV_BRANCH, debugRepo.dataSourceModeFlow.first())
        assertEquals(listOf(devEvent), debugRepo.allEventsFlow.first())
    }

    // =========================================================================
    // 仕様⑦: フォアグラウンド復帰時の自動鮮度チェック＆エラー時の前回データ保持
    // =========================================================================

    @Test
    fun spec7_foregroundAutoRefreshPreservesExistingEventsOnFailureAndRetriesWhenStale() = runTest {
        val initialEvent = ChildEvent(
            id = "evt_v1",
            dedupKey = "k:v1",
            title = "更新前イベント",
            eventDate = testToday,
            venueName = "前橋市子育てひろば",
            tags = listOf(EventTag.TALK),
            primarySourceUrl = "https://kosodate-hiroba.jp/",
        )
        val updatedEvent = ChildEvent(
            id = "evt_v2",
            dedupKey = "k:v2",
            title = "定期更新後の最新イベント",
            eventDate = testToday,
            venueName = "前橋中央イベント広場",
            tags = listOf(EventTag.MOVE),
            primarySourceUrl = "https://www.igoo.info/events/event/7770/",
        )

        var fetchCount = 0
        var nextResult: Result<EventsFeedResponse> =
            Result.success(
                EventsFeedResponse(
                    generatedAt = "2026-12-16T07:45:00+09:00",
                    events = listOf(initialEvent),
                )
            )
        // 2026-12-16 07:50 JST (= 2026-12-15T22:50:00Z)
        var currentNow = Instant.parse("2026-12-15T22:50:00Z")

        val controllableRemote = object : EventRemoteDataSource {
            override suspend fun fetchEvents(): Result<EventsFeedResponse> {
                fetchCount += 1
                return nextResult
            }
        }

        val repo = KosodateRepositoryImpl(
            remoteDataSource = controllableRemote,
            todayProvider = { testToday },
            nowProvider = { currentNow },
        )

        // 1. 初回起動でデータ取得成功（07:50 JST）
        repo.refreshEvents()
        assertEquals(1, fetchCount)
        assertEquals(listOf(initialEvent), repo.allEventsFlow.first())

        // 2. 10分後（08:00 JST）にフォアグラウンド復帰 → 1時間未満かつ 08:05 スロット未到達なので通信スキップ
        currentNow = Instant.parse("2026-12-15T23:00:00Z")
        repo.refreshEventsIfStale()
        assertEquals(1, fetchCount)

        // 3. 08:10 JST に復帰（08:05 定期配信スロット跨ぎ）→ 自動更新が走るが通信エラー発生
        currentNow = Instant.parse("2026-12-15T23:10:00Z")
        nextResult = Result.failure(RuntimeException("Offline on train"))
        repo.refreshEventsIfStale()
        assertEquals(2, fetchCount)
        // 【最重要】更新前のデータが消えずに画面に残り、更新日時つき黄バナー（StaleCacheWarning）に切り替わること
        assertEquals(listOf(initialEvent), repo.allEventsFlow.first())
        val warningState = repo.syncStateFlow.first()
        assertTrue(warningState is EventSyncState.StaleCacheWarning)
        assertEquals("2026/12/16 07:45", warningState.lastUpdatedDisplayText)

        // 4. 電波復帰後の 08:12 JST に再度フォアグラウンド復帰 → 前回失敗しているため再試行され最新データへ更新・黄バナー解除
        currentNow = Instant.parse("2026-12-15T23:12:00Z")
        nextResult = Result.success(
            EventsFeedResponse(
                generatedAt = "2026-12-16T08:02:00+09:00",
                events = listOf(updatedEvent),
            )
        )
        repo.refreshEventsIfStale()
        assertEquals(3, fetchCount)
        assertEquals(listOf(updatedEvent), repo.allEventsFlow.first())
        assertTrue(repo.syncStateFlow.first() is EventSyncState.Loaded)

        // 5. さらに 20分後（08:32 JST）に復帰 → 鮮度OKなのでスキップ
        currentNow = Instant.parse("2026-12-15T23:32:00Z")
        repo.refreshEventsIfStale()
        assertEquals(3, fetchCount)

        // 6. 1時間後（09:12 JST）に復帰 → TTL経過で再取得が走る
        currentNow = Instant.parse("2026-12-16T00:12:00Z")
        repo.refreshEventsIfStale()
        assertEquals(4, fetchCount)
    }

    // =========================================================================
    // 仕様⑧: カレンダー閲覧可能月範囲（当月1日〜3ヶ月先の計4ヶ月）の制限
    // =========================================================================

    @Test
    fun spec8_calendarDisplayWindowClampsToCurrentMonthThroughThreeMonthsAhead() {
        val today = LocalDate(2026, 12, 21)
        assertEquals(4, KosodateViewModel.TOTAL_DISPLAY_MONTHS)
        assertEquals(LocalDate(2026, 12, 1), KosodateViewModel.minMonthStartFor(today))
        assertEquals(LocalDate(2027, 3, 1), KosodateViewModel.maxMonthStartFor(today))

        // 先月を指定 → 当月へクランプ
        assertEquals(
            LocalDate(2026, 12, 1),
            KosodateViewModel.clampMonthStart(LocalDate(2026, 11, 1), today),
        )
        // 範囲内（翌月・3ヶ月先） → そのまま許可
        assertEquals(
            LocalDate(2027, 1, 1),
            KosodateViewModel.clampMonthStart(LocalDate(2027, 1, 1), today),
        )
        assertEquals(
            LocalDate(2027, 3, 1),
            KosodateViewModel.clampMonthStart(LocalDate(2027, 3, 1), today),
        )
        // 4ヶ月先を指定 → 3ヶ月先へクランプ
        assertEquals(
            LocalDate(2027, 3, 1),
            KosodateViewModel.clampMonthStart(LocalDate(2027, 4, 1), today),
        )
    }

    // =========================================================================
    // 仕様⑨: ローカルキャッシュ起動即時表示・全件洗い替え・赤/黄バナー切替＆ソース分離
    // =========================================================================

    @Test
    fun spec9_localCacheStartupDisplayAsyncReplaceAndBannerRules() = runTest {
        val inMemoryCache = mutableMapOf<EventDataSourceMode, CachedEventsSnapshot>()
        val fakeStorage = object : EventCacheStorage {
            override fun load(mode: EventDataSourceMode): CachedEventsSnapshot? = inMemoryCache[mode]
            override fun save(mode: EventDataSourceMode, snapshot: CachedEventsSnapshot) {
                if (mode != EventDataSourceMode.SEED) {
                    inMemoryCache[mode] = snapshot
                }
            }
        }

        val today = LocalDate(2026, 12, 21)
        val cachedEvent = ChildEvent(
            id = "cached_1",
            dedupKey = "k:cached_1",
            title = "キャッシュ済みイベント",
            eventDate = LocalDate(2026, 12, 25),
            venueName = "前橋市子育てひろば",
            tags = listOf(EventTag.TALK),
            primarySourceUrl = "https://kosodate-hiroba.jp/",
        )
        val freshEvent = ChildEvent(
            id = "fresh_1",
            dedupKey = "k:fresh_1",
            title = "最新取得イベント",
            eventDate = LocalDate(2027, 1, 10),
            venueName = "前橋中央イベント広場",
            tags = listOf(EventTag.MOVE),
            primarySourceUrl = "https://www.igoo.info/events/event/7770/",
        )
        val devEvent = ChildEvent(
            id = "dev_1",
            dedupKey = "k:dev_1",
            title = "検証データイベント",
            eventDate = LocalDate(2027, 1, 12),
            venueName = "前橋中央イベント広場",
            tags = listOf(EventTag.MAKE),
            primarySourceUrl = "https://www.igoo.info/events/event/7886/",
        )

        // 事前に本番キャッシュが存在する状態で起動（2026/12/21 18:00 JST 生成）
        inMemoryCache[EventDataSourceMode.PRODUCTION] = CachedEventsSnapshot(
            feed = EventsFeedResponse(
                generatedAt = "2026-12-21T18:00:00+09:00",
                events = listOf(cachedEvent),
            ),
            savedAtEpochMillis = Instant.parse("2026-12-21T09:05:00Z").toEpochMilliseconds(),
        )

        var prodResult: Result<EventsFeedResponse> = Result.failure(RuntimeException("Offline"))
        val prodRemote = object : EventRemoteDataSource {
            override suspend fun fetchEvents(): Result<EventsFeedResponse> = prodResult
        }
        val devRemote = object : EventRemoteDataSource {
            override suspend fun fetchEvents(): Result<EventsFeedResponse> =
                Result.success(
                    EventsFeedResponse(
                        generatedAt = "2026-12-21T19:00:00+09:00",
                        events = listOf(devEvent),
                    )
                )
        }

        val repo = KosodateRepositoryImpl(
            remoteDataSource = prodRemote,
            devRemoteDataSource = devRemote,
            debugSeedProvider = { d -> MaebashiSeedDataSource.getSeedEvents(d) },
            cacheStorage = fakeStorage,
            initialDataSourceMode = EventDataSourceMode.PRODUCTION,
            todayProvider = { today },
            nowProvider = { Instant.parse("2026-12-21T11:30:00Z") }, // 20:30 JST
        )

        // 1. 起動直後（通信前）にローカルキャッシュのイベントが即座に表示されること
        assertEquals(listOf(cachedEvent), repo.allEventsFlow.first())

        // 2. 起動時の非同期取得が失敗 → キャッシュ1件以上あるので黄バナー＆キャッシュ維持
        repo.refreshEvents()
        assertEquals(listOf(cachedEvent), repo.allEventsFlow.first())
        val warn = repo.syncStateFlow.first()
        assertTrue(warn is EventSyncState.StaleCacheWarning)
        assertEquals("2026/12/21 18:00", warn.lastUpdatedDisplayText)
        assertEquals(listOf(cachedEvent), inMemoryCache[EventDataSourceMode.PRODUCTION]?.feed?.events)

        // 3. 通信復旧して取得成功 → 画面もローカルキャッシュも全件洗い替えされ、黄バナー解除
        prodResult = Result.success(
            EventsFeedResponse(
                generatedAt = "2026-12-21T20:00:00+09:00",
                events = listOf(freshEvent),
            )
        )
        repo.refreshEvents()
        assertEquals(listOf(freshEvent), repo.allEventsFlow.first())
        assertEquals(listOf(freshEvent), inMemoryCache[EventDataSourceMode.PRODUCTION]?.feed?.events)
        assertTrue(repo.syncStateFlow.first() is EventSyncState.Loaded)

        // 4. DEV_BRANCH・SEED へ切り替えても PRODUCTION キャッシュが汚染されないこと
        repo.setDataSourceMode(EventDataSourceMode.DEV_BRANCH)
        assertEquals(listOf(devEvent), repo.allEventsFlow.first())
        assertEquals(listOf(devEvent), inMemoryCache[EventDataSourceMode.DEV_BRANCH]?.feed?.events)
        assertEquals(listOf(freshEvent), inMemoryCache[EventDataSourceMode.PRODUCTION]?.feed?.events)

        repo.setDataSourceMode(EventDataSourceMode.SEED)
        assertFalse(inMemoryCache.containsKey(EventDataSourceMode.SEED))
        assertEquals(listOf(freshEvent), inMemoryCache[EventDataSourceMode.PRODUCTION]?.feed?.events)

        // 5. キャッシュがすべて表示対象期間外（期限切れ）の状態でオフライン失敗 → 赤バナー（Error）になること
        val expiredCache = mutableMapOf(
            EventDataSourceMode.PRODUCTION to CachedEventsSnapshot(
                feed = EventsFeedResponse(
                    generatedAt = null,
                    events = listOf(cachedEvent.copy(eventDate = LocalDate(2026, 8, 1))),
                ),
                savedAtEpochMillis = Instant.parse("2026-08-01T00:00:00Z").toEpochMilliseconds(),
            )
        )
        val expiredRepo = KosodateRepositoryImpl(
            remoteDataSource = object : EventRemoteDataSource {
                override suspend fun fetchEvents(): Result<EventsFeedResponse> =
                    Result.failure(RuntimeException("Offline"))
            },
            cacheStorage = object : EventCacheStorage {
                override fun load(mode: EventDataSourceMode) = expiredCache[mode]
                override fun save(mode: EventDataSourceMode, snapshot: CachedEventsSnapshot) {
                    expiredCache[mode] = snapshot
                }
            },
            todayProvider = { today },
        )
        expiredRepo.refreshEvents()
        assertTrue(expiredRepo.syncStateFlow.first() is EventSyncState.Error)

        // 6. generatedAt が null の場合は savedAtEpochMillis が JST 24時間表記へフォールバックすること
        assertEquals(
            "2026/12/21 18:05",
            KosodateRepositoryImpl.formatUpdatedAtJst(
                generatedAt = null,
                savedAtEpochMillis = Instant.parse("2026-12-21T09:05:00Z").toEpochMilliseconds(),
            ),
        )
    }

    // =========================================================================
    // 仕様⑩: OS標準カレンダー登録ペイロード生成（時刻指定あり・開始のみ・終日）
    // =========================================================================

    @Test
    fun spec10_calendarExportPayloadHandlesTimedSingleStartAndAllDayEvents() {
        // 1. 開始・終了時刻あり（JST 10:30〜11:30）
        val timedEvent = ChildEvent(
            id = "cal_timed",
            dedupKey = "k:cal_timed",
            title = "ベビーマッサージ",
            summary = "親子でふれあい遊びを楽しみます。",
            eventDate = LocalDate(2026, 12, 22),
            startTime = LocalTime(10, 30),
            endTime = LocalTime(11, 30),
            venueName = "前橋市子育てひろば",
            address = "前橋市本町二丁目12番1号",
            tags = listOf(EventTag.MOVE),
            primarySourceUrl = "https://kosodate-hiroba.jp/events/test/",
        )
        val timedPayload = buildCalendarExportPayload(timedEvent)
        assertFalse(timedPayload.isAllDay)
        assertEquals("ベビーマッサージ", timedPayload.title)
        assertEquals("前橋市子育てひろば（前橋市本町二丁目12番1号）", timedPayload.location)
        assertTrue(timedPayload.notes.contains("親子でふれあい遊び"))
        assertTrue(timedPayload.notes.contains("https://kosodate-hiroba.jp/events/test/"))
        assertEquals(
            Instant.parse("2026-12-22T01:30:00Z").toEpochMilliseconds(),
            timedPayload.startEpochMillis,
        )
        assertEquals(
            Instant.parse("2026-12-22T02:30:00Z").toEpochMilliseconds(),
            timedPayload.endEpochMillis,
        )

        // 2. 開始時刻のみ（終了未指定 → 開始＋1時間を自動設定）
        val startOnlyEvent = timedEvent.copy(
            id = "cal_start_only",
            startTime = LocalTime(14, 0),
            endTime = null,
        )
        val startOnlyPayload = buildCalendarExportPayload(startOnlyEvent)
        assertFalse(startOnlyPayload.isAllDay)
        assertEquals(
            startOnlyPayload.startEpochMillis + 60L * 60L * 1000L,
            startOnlyPayload.endEpochMillis,
        )

        // 3. 時刻未指定（終日イベント → Android CalendarContract 準拠で UTC 00:00 〜 翌日 00:00）
        val allDayEvent = timedEvent.copy(
            id = "cal_all_day",
            startTime = null,
            endTime = null,
        )
        val allDayPayload = buildCalendarExportPayload(allDayEvent)
        assertTrue(allDayPayload.isAllDay)
        assertEquals(
            Instant.parse("2026-12-22T00:00:00Z").toEpochMilliseconds(),
            allDayPayload.startEpochMillis,
        )
        assertEquals(
            Instant.parse("2026-12-23T00:00:00Z").toEpochMilliseconds(),
            allDayPayload.endEpochMillis,
        )
    }

    // =========================================================================
    // 仕様⑪: 子ども情報・設定・参加ステータスの永続化＆アプリ再起動後の復元 (#7)
    // =========================================================================

    @Test
    fun spec11_userStatePersistenceRestoresChildrenSettingsAndStatusesAcrossRestarts() = runTest {
        var persistedRawJson: String? = null
        val roundTripJsonStorage = object : UserStateStorage {
            override fun load(): PersistedUserState? = persistedRawJson?.let { UserStateCodec.decode(it) }
            override fun save(state: PersistedUserState) {
                persistedRawJson = UserStateCodec.encode(state)
            }
        }

        val sampleEvent = ChildEvent(
            id = "evt_persist_1",
            dedupKey = "k:persist_1",
            title = "親子リトミック",
            eventDate = testTomorrow,
            venueName = "前橋市子育てひろば",
            tags = listOf(EventTag.LISTEN),
            primarySourceUrl = "https://kosodate-hiroba.jp/",
        )
        val sampleEvent2 = sampleEvent.copy(id = "evt_persist_2", dedupKey = "k:persist_2")

        // 1回目起動: 子ども2人追加→1人編集→1人削除、設定変更、ステータス更新（UNSET戻し含む）
        val firstSessionRepo = KosodateRepositoryImpl(
            userStateStorage = roundTripJsonStorage,
            initialEvents = listOf(sampleEvent, sampleEvent2),
            todayProvider = { testToday },
        )
        firstSessionRepo.upsertChild(
            ChildProfile(id = "c1", label = "第一子", birthDate = LocalDate(2023, 5, 10), sortOrder = 0)
        )
        firstSessionRepo.upsertChild(
            ChildProfile(id = "c2", label = "第二子", birthDate = LocalDate(2026, 2, 1), sortOrder = 1)
        )
        firstSessionRepo.upsertChild(
            ChildProfile(id = "c1", label = "たろう", birthDate = LocalDate(2023, 5, 10), sortOrder = 0)
        )
        firstSessionRepo.updateSettings(
            UserSettings(
                includeAmbiguousAge = false,
                pushEnabled = false,
                notifyHour = 20,
                notifyMinute = 30,
            )
        )
        firstSessionRepo.updateEventStatus("evt_persist_1", ParticipationStatus.GOING, testToday)
        firstSessionRepo.updateEventStatus("evt_persist_2", ParticipationStatus.INTERESTED, testToday)
        // UNSET に戻したエントリは保存マップから除去されること
        firstSessionRepo.updateEventStatus("evt_persist_2", ParticipationStatus.UNSET, testToday)
        firstSessionRepo.deleteChild("c2")

        assertTrue(persistedRawJson != null)

        // 2回目起動（アプリ再起動をシミュレート: 新しい Repository インスタンスを生成）
        val restartedRepo = KosodateRepositoryImpl(
            userStateStorage = roundTripJsonStorage,
            initialEvents = listOf(sampleEvent, sampleEvent2),
            todayProvider = { testToday },
        )

        val restoredChildren = restartedRepo.childrenFlow.first()
        assertEquals(1, restoredChildren.size)
        assertEquals("c1", restoredChildren[0].id)
        assertEquals("たろう", restoredChildren[0].label)
        assertEquals(LocalDate(2023, 5, 10), restoredChildren[0].birthDate)

        val restoredSettings = restartedRepo.settingsFlow.first()
        assertEquals(false, restoredSettings.includeAmbiguousAge)
        assertEquals(false, restoredSettings.pushEnabled)
        assertEquals(20, restoredSettings.notifyHour)
        assertEquals(30, restoredSettings.notifyMinute)

        val restoredStatuses = restartedRepo.statusesFlow.first()
        assertEquals(mapOf("evt_persist_1" to ParticipationStatus.GOING), restoredStatuses)

        // 破損した JSON を読み込んでもクラッシュせず安全に null へフォールバックすること
        assertEquals(null, UserStateCodec.decode("{broken json"))
    }

    // =========================================================================
    // 仕様⑫: 前日通知の設定時刻を過ぎた過去アラームの即時発火防止 (#10)
    // =========================================================================

    @Test
    fun spec12_pastTriggerTimeNeverSchedulesImmediateAlarm() = runTest {
        val tomorrowEvent = ChildEvent(
            id = "evt_tomorrow_late",
            dedupKey = "k:tomorrow_late",
            title = "明日のリトミック",
            eventDate = testTomorrow, // 2026-11-16 → 前日通知日は 2026-11-15
            venueName = "前橋市子育てひろば",
            tags = listOf(EventTag.LISTEN),
            primarySourceUrl = "https://kosodate-hiroba.jp/",
        )
        val dayAfterTomorrowEvent = ChildEvent(
            id = "evt_day_after_tomorrow",
            dedupKey = "k:day_after_tomorrow",
            title = "明後日の工作教室",
            eventDate = LocalDate(2026, 11, 17), // 前日通知日は 2026-11-16
            venueName = "前橋市児童文化センター",
            tags = listOf(EventTag.MAKE),
            primarySourceUrl = "https://www.city.maebashi.gunma.jp/",
        )
        val settings1900 = UserSettings(pushEnabled = true, notifyHour = 19, notifyMinute = 0)

        // 18:59 時点: 明日イベントの19:00通知はまだ未来なので予約対象
        assertTrue(
            NotificationPlanner.shouldScheduleNotification(
                event = tomorrowEvent,
                status = ParticipationStatus.GOING,
                settings = settings1900,
                today = testToday,
                nowTime = LocalTime(18, 59),
            )
        )
        // 19:00 ちょうど・21:00 時点: すでに設定時刻を過ぎているため予約対象外
        assertFalse(
            NotificationPlanner.shouldScheduleNotification(
                event = tomorrowEvent,
                status = ParticipationStatus.GOING,
                settings = settings1900,
                today = testToday,
                nowTime = LocalTime(19, 0),
            )
        )
        assertFalse(
            NotificationPlanner.shouldScheduleNotification(
                event = tomorrowEvent,
                status = ParticipationStatus.INTERESTED,
                settings = settings1900,
                today = testToday,
                nowTime = LocalTime(21, 0),
            )
        )
        // 21:00 時点でも明後日イベント（前日通知日は明日）は予約対象
        assertTrue(
            NotificationPlanner.shouldScheduleNotification(
                event = dayAfterTomorrowEvent,
                status = ParticipationStatus.GOING,
                settings = settings1900,
                today = testToday,
                nowTime = LocalTime(21, 0),
            )
        )

        // Repository 経由で 21:00 JST に登録した場合: 明日イベントはスケジュールされず cancel、明後日イベントのみ予約されること
        val scheduler = RecordingNotificationScheduler()
        // 2026-11-15 21:00 JST (= 2026-11-15T12:00:00Z)
        val lateNightJst = Instant.parse("2026-11-15T12:00:00Z")
        val repo = KosodateRepositoryImpl(
            notificationScheduler = scheduler,
            initialEvents = listOf(tomorrowEvent, dayAfterTomorrowEvent),
            initialSettings = settings1900,
            todayProvider = { testToday },
            nowProvider = { lateNightJst },
        )

        repo.updateEventStatus(tomorrowEvent.id, ParticipationStatus.GOING, testToday)
        assertFalse(scheduler.activeNotifications.containsKey(tomorrowEvent.id))
        assertTrue(scheduler.cancelledEventIds.contains(tomorrowEvent.id))

        repo.updateEventStatus(dayAfterTomorrowEvent.id, ParticipationStatus.GOING, testToday)
        assertTrue(scheduler.activeNotifications.containsKey(dayAfterTomorrowEvent.id))
    }

    @Test
    fun eventDetailSheet_externalLinksOrderAndWebSearchUrl() {
        // 通常イベントは primarySourceUrl を先頭に、重複除外して並べる
        val normalLinks = buildEventExternalLinks(
            primarySourceUrl = "https://kosodate-hiroba.jp/events/sample-1/",
            subSourceUrls = listOf(
                "https://www.igoo.info/events/event/7770/",
                "https://www.instagram.com/maebashi_jidoubunka_/",
                "https://kosodate-hiroba.jp/events/sample-1/",
            ),
        )
        assertEquals(3, normalLinks.size)
        assertEquals("前橋市子育てひろばページ", normalLinks[0].label)
        assertEquals("igooイベントページ", normalLinks[1].label)
        assertEquals("Instagramアカウント", normalLinks[2].label)

        // 社協ページ出典で主催者SNS等がある場合は、最新情報を得やすい主催者側リンクを先に並べる
        val salonLinks = buildEventExternalLinks(
            primarySourceUrl = "https://www.mae-shakyo.or.jp/kodomo/folder108/kosodate_salon.html",
            subSourceUrls = listOf(
                "https://www.instagram.com/simokawafuchi_kosodatesalon/",
            ),
        )
        assertEquals(2, salonLinks.size)
        assertEquals("Instagramアカウント", salonLinks[0].label)
        assertEquals("前橋市社会福祉協議会ページ", salonLinks[1].label)

        // こども食堂の X / 公式LINE / 案内チラシPDF も適切なラベルになること
        val shokudoLinks = buildEventExternalLinks(
            primarySourceUrl = "https://www.mae-shakyo.or.jp/kodomo/kodomo-shokudou/post.html#08",
            subSourceUrls = listOf(
                "https://twitter.com/kbix_sns",
                "https://line.me/R/ti/p/@example",
                "https://www.mae-shakyo.or.jp/kodomo/item/sample.pdf",
            ),
        )
        assertEquals(4, shokudoLinks.size)
        assertEquals("X（旧Twitter）", shokudoLinks[0].label)
        assertEquals("公式LINE", shokudoLinks[1].label)
        assertEquals("案内チラシ（PDF）", shokudoLinks[2].label)
        assertEquals("前橋市社会福祉協議会ページ", shokudoLinks[3].label)

        // ウェブ検索クエリは「前橋」・会場名を重複なく補完し、UTF-8 パーセントエンコードされた Google 検索 URL を返す
        val salonEvent = ChildEvent(
            id = "evt_salon",
            dedupKey = "k:salon",
            title = "下川淵地区子育てサロン",
            eventDate = testToday,
            venueName = "下川淵公民館",
            isAgeAmbiguous = false,
            tags = listOf(EventTag.TALK),
            primarySourceUrl = "https://www.mae-shakyo.or.jp/kodomo/folder108/kosodate_salon.html",
        )
        assertEquals("前橋 下川淵地区子育てサロン 下川淵公民館", buildEventWebSearchQuery(salonEvent))
        val searchUrl = buildEventWebSearchUrl(salonEvent)
        assertTrue(searchUrl.startsWith("https://www.google.com/search?q="))
        assertTrue("+" in searchUrl)
        assertFalse(" " in searchUrl)

        // タイトルにすでに「まえばし」や会場名が含まれる場合は重複追加しない
        val maebashiEvent = salonEvent.copy(
            title = "まえばしこどもフェス2026",
            venueName = "前橋中央イベント広場",
        )
        assertEquals("まえばしこどもフェス2026 前橋中央イベント広場", buildEventWebSearchQuery(maebashiEvent))
    }
}
