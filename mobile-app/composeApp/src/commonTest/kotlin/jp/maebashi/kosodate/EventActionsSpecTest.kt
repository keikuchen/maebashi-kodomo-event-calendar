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
import jp.maebashi.kosodate.ui.calendar.buildVenueMapQuery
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
import kotlin.test.assertNull
import kotlin.test.assertTrue


/**
 * OSカレンダー連携ペイロードおよびイベント詳細モーダル外部リンク・ウェブ検索URL生成の単体テスト
 */
class EventActionsSpecTest {
    private val testToday = LocalDate(2026, 11, 15)
    private val testTomorrow = LocalDate(2026, 11, 16)
    // 2026-11-15 10:00 JST (= 2026-11-15T01:00:00Z): 19:00 前日通知時刻より前の安定したテスト基準時刻
    private val testTodayMorningJst = Instant.parse("2026-11-15T01:00:00Z")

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

    @Test
    fun eventDetailSheet_venueMapQueryResolutionAndAbstractExclusion() {
        // 1. 住所＋会場名あり（住所の括弧補足は除いて検索精度を高める）
        val hiyoshiEvent = ChildEvent(
            id = "evt_hiyoshi",
            dedupKey = "k:hiyoshi",
            title = "親子体操教室",
            eventDate = testToday,
            venueName = "日吉児童館",
            address = "前橋市日吉町二丁目17-10（総合福祉会館内）",
            tags = listOf(EventTag.MOVE),
            primarySourceUrl = "https://www.city.maebashi.gunma.jp/material/files/group/187/hiyoshi91.pdf",
        )
        assertEquals("前橋市日吉町二丁目17-10 日吉児童館", buildVenueMapQuery(hiyoshiEvent))

        // 2. 住所なし・市名なし会場 → 「群馬県前橋市 」を補完
        val noAddressEvent = hiyoshiEvent.copy(
            venueName = "下川淵公民館",
            address = null,
        )
        assertEquals("群馬県前橋市 下川淵公民館", buildVenueMapQuery(noAddressEvent))

        // 3. 住所なし・会場名に「前橋」を含む → 重複補完しない
        val maebashiNamedEvent = hiyoshiEvent.copy(
            venueName = "前橋市児童文化センター",
            address = null,
        )
        assertEquals("前橋市児童文化センター", buildVenueMapQuery(maebashiNamedEvent))

        // 4. オンライン・未定・前橋市内などの抽象会場は null（タップ不可）
        listOf("オンライン", "Zoom開催", "未定", "前橋市内", "市内各所", "").forEach { abstractVenue ->
            assertNull(
                buildVenueMapQuery(hiyoshiEvent.copy(venueName = abstractVenue, address = null)),
                "Expected null map query for venue='$abstractVenue'",
            )
        }
    }
}
