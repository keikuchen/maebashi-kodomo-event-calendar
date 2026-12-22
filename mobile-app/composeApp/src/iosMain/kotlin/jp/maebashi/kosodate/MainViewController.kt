package jp.maebashi.kosodate

import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.window.ComposeUIViewController
import jp.maebashi.kosodate.data.IosEventCacheStorage
import jp.maebashi.kosodate.data.IosUserStateStorage
import jp.maebashi.kosodate.data.KosodateRepositoryImpl
import jp.maebashi.kosodate.data.KtorEventRemoteDataSource
import jp.maebashi.kosodate.data.MaebashiSeedDataSource
import jp.maebashi.kosodate.platform.IosExternalUrlLauncher
import jp.maebashi.kosodate.platform.IosLocalNotificationScheduler
import jp.maebashi.kosodate.platform.IosNotificationBridge
import jp.maebashi.kosodate.ui.MaebashiKosodateApp
import platform.UIKit.UIViewController

/**
 * iOS エントリポイント UIViewController 生成関数
 * @param enableDebugSeedMenu Swift 側の `#if DEBUG` から渡されるフラグ（Release では常に false）
 */
fun MainViewController(
    enableDebugSeedMenu: Boolean = false,
): UIViewController = ComposeUIViewController {
    IosNotificationBridge.installDelegateIfNeeded()
    val notificationScheduler = remember { IosLocalNotificationScheduler() }
    val urlLauncher = remember { IosExternalUrlLauncher() }
    val repository = remember(enableDebugSeedMenu) {
        KosodateRepositoryImpl(
            notificationScheduler = notificationScheduler,
            remoteDataSource = KtorEventRemoteDataSource(),
            devRemoteDataSource = if (enableDebugSeedMenu) {
                KtorEventRemoteDataSource(feedUrl = KtorEventRemoteDataSource.DEV_EVENTS_FEED_URL)
            } else {
                null
            },
            debugSeedProvider = if (enableDebugSeedMenu) {
                { today -> MaebashiSeedDataSource.getSeedEvents(today) }
            } else {
                null
            },
            cacheStorage = IosEventCacheStorage(),
            userStateStorage = IosUserStateStorage(),
        )
    }
    val pendingNotificationEventId by IosNotificationBridge.tappedEventId.collectAsState()

    MaebashiKosodateApp(
        repository = repository,
        urlLauncher = urlLauncher,
        pendingNotificationEventId = pendingNotificationEventId,
        onConsumeNotificationEvent = IosNotificationBridge::consumeTappedEventId,
    )
}
