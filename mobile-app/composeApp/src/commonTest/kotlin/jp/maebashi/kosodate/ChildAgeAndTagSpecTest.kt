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
 * 子どもの最大6文字ラベル・デフォルト値・開催日時点の月齢マッチング・5タグフィルタの単体テスト
 */
class ChildAgeAndTagSpecTest {
    private val testToday = LocalDate(2026, 11, 15)
    private val testTomorrow = LocalDate(2026, 11, 16)
    // 2026-11-15 10:00 JST (= 2026-11-15T01:00:00Z): 19:00 前日通知時刻より前の安定したテスト基準時刻
    private val testTodayMorningJst = Instant.parse("2026-11-15T01:00:00Z")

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

}
