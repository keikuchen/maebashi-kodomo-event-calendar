package jp.maebashi.kosodate

import androidx.compose.runtime.remember
import androidx.compose.ui.window.ComposeUIViewController
import jp.maebashi.kosodate.data.KosodateRepositoryImpl
import jp.maebashi.kosodate.data.KtorEventRemoteDataSource
import jp.maebashi.kosodate.platform.IosExternalUrlLauncher
import jp.maebashi.kosodate.platform.IosLocalNotificationScheduler
import jp.maebashi.kosodate.ui.MaebashiKosodateApp
import platform.UIKit.UIViewController

/**
 * iOS エントリポイント UIViewController 生成関数
 */
fun MainViewController(): UIViewController = ComposeUIViewController {
    val notificationScheduler = remember { IosLocalNotificationScheduler() }
    val urlLauncher = remember { IosExternalUrlLauncher() }
    val repository = remember {
        KosodateRepositoryImpl(
            notificationScheduler = notificationScheduler,
            remoteDataSource = KtorEventRemoteDataSource(),
        )
    }

    MaebashiKosodateApp(
        repository = repository,
        urlLauncher = urlLauncher,
    )
}
