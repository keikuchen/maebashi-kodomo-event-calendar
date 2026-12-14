package jp.maebashi.kosodate.platform

import androidx.activity.BackEventCompat
import androidx.activity.compose.PredictiveBackHandler
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.tween
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.TransformOrigin
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch

/**
 * Android 向け予測型戻るジェスチャー（Predictive Back）対応コンテナ
 * スワイプ進捗（0f..1f）とスワイプ端（左/右）に応じて画面を縮小・スライド・角丸化し、
 * 背後にあるカレンダー画面をプレビューしながら戻るアニメーションを行う。
 */
@Composable
actual fun PlatformSwipeBackContainer(
    visible: Boolean,
    onBack: () -> Unit,
    modifier: Modifier,
    content: @Composable () -> Unit,
) {
    if (!visible) return

    val progressAnim = remember { Animatable(0f) }
    var swipeEdge by remember { mutableIntStateOf(BackEventCompat.EDGE_LEFT) }
    val coroutineScope = rememberCoroutineScope()

    PredictiveBackHandler(enabled = visible) { progressFlow ->
        try {
            progressFlow.collect { backEvent ->
                swipeEdge = backEvent.swipeEdge
                progressAnim.snapTo(backEvent.progress.coerceIn(0f, 1f))
            }
            onBack()
        } catch (_: CancellationException) {
            coroutineScope.launch {
                progressAnim.animateTo(
                    targetValue = 0f,
                    animationSpec = tween(durationMillis = 180),
                )
            }
        }
    }

    Box(
        modifier = modifier
            .fillMaxSize()
            .graphicsLayer {
                val p = progressAnim.value
                if (p > 0f) {
                    val scale = 1f - (0.10f * p)
                    scaleX = scale
                    scaleY = scale
                    // 左端スワイプ時は右側を軸に右へ、右端スワイプ時は左側を軸に左へ寄せる
                    val isLeftEdge = swipeEdge == BackEventCompat.EDGE_LEFT
                    transformOrigin = TransformOrigin(
                        pivotFractionX = if (isLeftEdge) 0.85f else 0.15f,
                        pivotFractionY = 0.5f,
                    )
                    val maxShiftPx = 24.dp.toPx()
                    translationX = if (isLeftEdge) maxShiftPx * p else -maxShiftPx * p
                    shape = RoundedCornerShape((28f * p).dp)
                    clip = true
                    shadowElevation = (12f * p).dp.toPx()
                }
            }
    ) {
        content()
    }
}
