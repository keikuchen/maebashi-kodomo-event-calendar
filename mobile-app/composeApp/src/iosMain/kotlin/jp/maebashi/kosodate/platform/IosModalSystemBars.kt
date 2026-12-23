package jp.maebashi.kosodate.platform

import androidx.compose.runtime.Composable

/**
 * iOS は Info.plist の UIUserInterfaceStyle = Light でアプリ全体がライト固定のため No-op
 */
@Composable
actual fun PlatformLightSystemBarsForModal() = Unit
