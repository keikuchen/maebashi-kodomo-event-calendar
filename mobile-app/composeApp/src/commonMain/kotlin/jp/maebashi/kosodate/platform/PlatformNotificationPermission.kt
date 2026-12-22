package jp.maebashi.kosodate.platform

import androidx.compose.runtime.Composable

/**
 * OS の通知パーミッションをリクエストするアクションを返す。
 * - Android 13 (API 33) 以上: `POST_NOTIFICATIONS` の実行時パーミッションダイアログを表示
 * - Android 12 以下: インストール時付与のため No-op
 * - iOS: `UNUserNotificationCenter.requestAuthorizationWithOptions` を呼び出す
 */
@Composable
expect fun rememberRequestNotificationPermissionAction(): () -> Unit
