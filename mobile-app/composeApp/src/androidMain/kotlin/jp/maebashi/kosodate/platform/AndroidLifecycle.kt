package jp.maebashi.kosodate.platform

import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.rememberUpdatedState
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner

/**
 * Android 向けフォアグラウンド復帰監視（`Lifecycle.Event.ON_START` を検知）
 */
@Composable
actual fun PlatformForegroundObserver(
    onForeground: () -> Unit,
) {
    val lifecycleOwner = LocalLifecycleOwner.current
    val currentOnForeground by rememberUpdatedState(onForeground)

    DisposableEffect(lifecycleOwner) {
        var hasStartedOnce = false
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_START) {
                if (hasStartedOnce) {
                    currentOnForeground()
                } else {
                    hasStartedOnce = true
                }
            }
        }
        lifecycleOwner.lifecycle.addObserver(observer)
        onDispose {
            lifecycleOwner.lifecycle.removeObserver(observer)
        }
    }
}
