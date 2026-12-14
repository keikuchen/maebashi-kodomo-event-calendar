package jp.maebashi.kosodate.platform

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier

@Composable
actual fun PlatformSwipeBackContainer(
    enabled: Boolean,
    onBack: () -> Unit,
    modifier: Modifier,
    content: @Composable () -> Unit,
) {
    BackHandler(enabled = enabled, onBack = onBack)
    Box(modifier = modifier.fillMaxSize()) {
        content()
    }
}
