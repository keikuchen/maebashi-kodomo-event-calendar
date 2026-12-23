package jp.maebashi.kosodate.platform

import androidx.compose.runtime.Composable

/**
 * ModalBottomSheet や AlertDialog などの別ウィンドウ（Dialog Window）表示時に、
 * 端末がダークモードであってもステータスバー・ナビゲーションバーの文字・アイコンを
 * ライトテーマ用の黒表示に維持するプラットフォームフック。
 */
@Composable
expect fun PlatformLightSystemBarsForModal()
