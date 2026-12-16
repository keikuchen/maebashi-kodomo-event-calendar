package jp.maebashi.kosodate.platform

import androidx.compose.runtime.Composable

/**
 * アプリがバックグラウンドからフォアグラウンドへ復帰したタイミングを監視し、[onForeground] を呼び出す。
 * （アプリを終了せず使い続けた際も、古いデータのまま放置されないよう自動鮮度チェックを行うために使用）
 */
@Composable
expect fun PlatformForegroundObserver(
    onForeground: () -> Unit,
)
