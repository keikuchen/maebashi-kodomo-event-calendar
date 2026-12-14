package jp.maebashi.kosodate.platform

import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier

/**
 * プラットフォーム標準の画面遷移アニメーション・戻る操作に対応するコンテナ
 * - Android: 予測型戻るジェスチャー（Predictive Back）をハンドルして [onBack] を実行
 * - iOS: 横スライドによる遷移（右からスライドイン／右へスライドアウト）および画面左端スワイプバックを提供
 */
@Composable
expect fun PlatformSwipeBackContainer(
    visible: Boolean,
    onBack: () -> Unit,
    modifier: Modifier = Modifier,
    content: @Composable () -> Unit,
)
