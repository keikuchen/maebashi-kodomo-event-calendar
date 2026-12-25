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
 * 前日プッシュ通知の厳格な対象制限（GOING / INTERESTED のみ通知）および過去時刻スキップの単体テスト
 */
class NotificationSpecTest {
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
}
