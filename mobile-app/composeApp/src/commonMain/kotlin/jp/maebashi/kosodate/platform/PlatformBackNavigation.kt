package jp.maebashi.kosodate.platform

import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier

/**
 * プラットフォーム標準の「戻る」操作・スワイプバックに対応するコンテナ
 * - Android: システムの戻るボタン／スワイプバックジェスチャーをハンドルして [onBack] を実行
 * - iOS: 画面左端からの右方向スワイプジェスチャーに追従して [onBack] を実行
 */
@Composable
expect fun PlatformSwipeBackContainer(
    enabled: Boolean,
    onBack: () -> Unit,
    modifier: Modifier = Modifier,
    content: @Composable () -> Unit,
)
