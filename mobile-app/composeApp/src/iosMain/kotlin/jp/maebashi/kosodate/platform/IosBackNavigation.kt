package jp.maebashi.kosodate.platform

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.tween
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.offset
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch
import kotlin.math.roundToInt

/**
 * iOS 向け画面左端からのスワイプバック実装
 * 画面左端（44dp 以内）から右方向へ一定距離スワイプすると [onBack] を実行する
 */
@Composable
actual fun PlatformSwipeBackContainer(
    enabled: Boolean,
    onBack: () -> Unit,
    modifier: Modifier,
    content: @Composable () -> Unit,
) {
    val density = LocalDensity.current
    val edgeThresholdPx = with(density) { 44.dp.toPx() }
    val backTriggerPx = with(density) { 88.dp.toPx() }
    val offsetX = remember { Animatable(0f) }
    val coroutineScope = rememberCoroutineScope()

    Box(
        modifier = modifier
            .fillMaxSize()
            .pointerInput(enabled) {
                if (!enabled) return@pointerInput
                var trackingEdgeSwipe = false
                detectHorizontalDragGestures(
                    onDragStart = { startOffset ->
                        trackingEdgeSwipe = startOffset.x <= edgeThresholdPx
                    },
                    onHorizontalDrag = { change, dragAmount ->
                        if (trackingEdgeSwipe) {
                            change.consume()
                            val nextValue = (offsetX.value + dragAmount).coerceAtLeast(0f)
                            coroutineScope.launch {
                                offsetX.snapTo(nextValue)
                            }
                        }
                    },
                    onDragEnd = {
                        if (trackingEdgeSwipe) {
                            val shouldPop = offsetX.value >= backTriggerPx
                            trackingEdgeSwipe = false
                            coroutineScope.launch {
                                if (shouldPop) {
                                    onBack()
                                    offsetX.snapTo(0f)
                                } else {
                                    offsetX.animateTo(0f, animationSpec = tween(durationMillis = 180))
                                }
                            }
                        }
                    },
                    onDragCancel = {
                        if (trackingEdgeSwipe) {
                            trackingEdgeSwipe = false
                            coroutineScope.launch {
                                offsetX.animateTo(0f, animationSpec = tween(durationMillis = 180))
                            }
                        }
                    },
                )
            }
            .offset { IntOffset(offsetX.value.roundToInt(), 0) }
            .shadow(elevation = if (offsetX.value > 0f) 8.dp else 0.dp)
    ) {
        content()
    }
}
