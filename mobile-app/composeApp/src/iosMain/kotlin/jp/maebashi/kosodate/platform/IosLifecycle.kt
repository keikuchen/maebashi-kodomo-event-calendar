package jp.maebashi.kosodate.platform

import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.rememberUpdatedState
import platform.Foundation.NSNotificationCenter
import platform.Foundation.NSOperationQueue
import platform.UIKit.UIApplicationWillEnterForegroundNotification

/**
 * iOS 向けフォアグラウンド復帰監視（`UIApplicationWillEnterForegroundNotification` を検知）
 */
@Composable
actual fun PlatformForegroundObserver(
    onForeground: () -> Unit,
) {
    val currentOnForeground by rememberUpdatedState(onForeground)

    DisposableEffect(Unit) {
        val center = NSNotificationCenter.defaultCenter
        val observer = center.addObserverForName(
            name = UIApplicationWillEnterForegroundNotification,
            `object` = null,
            queue = NSOperationQueue.mainQueue,
        ) { _ ->
            currentOnForeground()
        }
        onDispose {
            center.removeObserver(observer)
        }
    }
}
