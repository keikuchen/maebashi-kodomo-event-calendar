package jp.maebashi.kosodate.platform

import androidx.compose.runtime.Composable

/**
 * 各 OS 標準のオープンソースライセンス画面を開くアクションを返す
 * - Android: Google 公式 OssLicensesMenuActivity を起動
 * - iOS: Settings.bundle を表示する iOS 標準の「設定」アプリの該当ページを開く
 */
@Composable
expect fun rememberOpenOssLicensesAction(): () -> Unit
