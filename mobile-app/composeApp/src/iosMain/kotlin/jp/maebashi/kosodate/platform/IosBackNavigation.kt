package jp.maebashi.kosodate.platform

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.offset
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch
import kotlin.math.roundToInt

/**
 * iOS 向け横スライド遷移＆画面左端スワイプバック実装
 * - 表示時: 右端から左へスライドイン
 * - 戻るボタン押下時: 現在位置から右端へスライドアウト
 * - 左端スワイプバック時: 指に追従して右へスライドし、閾値を超えるとそのまま右端までスライドアウトして [onBack] を実行
 */
@Composable
actual fun PlatformSwipeBackContainer(
    visible: Boolean,
    onBack: () -> Unit,
    modifier: Modifier,
    content: @Composable () -> Unit,
) {
    var shouldCompose by remember { mutableStateOf(visible) }
    if (visible && !shouldCompose) {
        shouldCompose = true
    }
    if (!shouldCompose) return

    BoxWithConstraints(modifier = modifier.fillMaxSize()) {
        val density = LocalDensity.current
        val widthPx = constraints.maxWidth.toFloat().coerceAtLeast(1f)
        val edgeThresholdPx = with(density) { 44.dp.toPx() }
        val backTriggerPx = (widthPx * 0.25f).coerceAtLeast(with(density) { 80.dp.toPx() })

        // 初回フレームのチラつきを防ぐため、画面右端（widthPx）を初期位置として開始
        val offsetX = remember { Animatable(widthPx) }
        val coroutineScope = rememberCoroutineScope()

        LaunchedEffect(visible, widthPx) {
            if (visible) {
                offsetX.animateTo(
                    targetValue = 0f,
                    animationSpec = tween(
                        durationMillis = 300,
                        easing = FastOutSlowInEasing,
                    ),
                )
            } else {
                if (offsetX.value < widthPx) {
                    offsetX.animateTo(
                        targetValue = widthPx,
                        animationSpec = tween(
                            durationMillis = 260,
                            easing = FastOutSlowInEasing,
                        ),
                    )
                }
                shouldCompose = false
            }
        }

        val slideFraction = (offsetX.value / widthPx).coerceIn(0f, 1f)
        val scrimAlpha = 0.14f * (1f - slideFraction)

        Box(modifier = Modifier.fillMaxSize()) {
            // スライド中の背後ディム（iOS 標準のプッシュ遷移表現）
            if (scrimAlpha > 0.001f) {
                Box(
                    modifier = Modifier
                        .fillMaxSize()
                        .background(Color.Black.copy(alpha = scrimAlpha))
                )
            }

            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .pointerInput(visible, widthPx) {
                        if (!visible) return@pointerInput
                        var trackingEdgeSwipe = false
                        detectHorizontalDragGestures(
                            onDragStart = { startOffset ->
                                trackingEdgeSwipe = startOffset.x <= edgeThresholdPx
                            },
                            onHorizontalDrag = { change, dragAmount ->
                                if (trackingEdgeSwipe) {
                                    change.consume()
                                    val nextValue = (offsetX.value + dragAmount).coerceIn(0f, widthPx)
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
                                            offsetX.animateTo(
                                                targetValue = widthPx,
                                                animationSpec = tween(
                                                    durationMillis = 200,
                                                    easing = FastOutSlowInEasing,
                                                ),
                                            )
                                            onBack()
                                        } else {
                                            offsetX.animateTo(
                                                targetValue = 0f,
                                                animationSpec = tween(
                                                    durationMillis = 200,
                                                    easing = FastOutSlowInEasing,
                                                ),
                                            )
                                        }
                                    }
                                }
                            },
                            onDragCancel = {
                                if (trackingEdgeSwipe) {
                                    trackingEdgeSwipe = false
                                    coroutineScope.launch {
                                        offsetX.animateTo(
                                            targetValue = 0f,
                                            animationSpec = tween(
                                                durationMillis = 200,
                                                easing = FastOutSlowInEasing,
                                            ),
                                        )
                                    }
                                }
                            },
                        )
                    }
                    .offset { IntOffset(offsetX.value.roundToInt(), 0) }
                    .shadow(elevation = if (offsetX.value > 0f && offsetX.value < widthPx) 10.dp else 0.dp)
            ) {
                content()
            }
        }
    }
}
