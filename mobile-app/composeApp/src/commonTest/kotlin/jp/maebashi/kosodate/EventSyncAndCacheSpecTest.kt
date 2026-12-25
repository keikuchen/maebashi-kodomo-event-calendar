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
 * 本番/検証/シードデータ分離・フォアグラウンド自動更新・カレンダー表示範囲・ローカルキャッシュ・永続化の単体テスト
 */
class EventSyncAndCacheSpecTest {
    private val testToday = LocalDate(2026, 11, 15)
    private val testTomorrow = LocalDate(2026, 11, 16)
    // 2026-11-15 10:00 JST (= 2026-11-15T01:00:00Z): 19:00 前日通知時刻より前の安定したテスト基準時刻
    private val testTodayMorningJst = Instant.parse("2026-11-15T01:00:00Z")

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
}
