package jp.maebashi.kosodate.platform

import android.os.Build
import android.view.View
import android.view.Window
import androidx.compose.runtime.Composable
import androidx.compose.runtime.SideEffect
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.window.DialogWindowProvider
import androidx.core.view.WindowInsetsControllerCompat

/**
 * Android の Compose ModalBottomSheet / AlertDialog は Activity とは別の Dialog Window を生成し、
 * Material 3 の既定動作でシステムダークモード時にステータスバー文字を白へ切り替えてしまうため、
 * 本アプリ（ライトテーマ固定）に合わせて黒アイコンを強制適用する。
 */
@Composable
actual fun PlatformLightSystemBarsForModal() {
    val view = LocalView.current
    SideEffect {
        val window = (view.parent as? DialogWindowProvider)?.window ?: return@SideEffect
        applyLightSystemBars(window, view)
        // Material 3 の内部初期化が同一フレーム後段で上書きするケースにも備えてポスト実行
        view.post {
            applyLightSystemBars(window, view)
        }
    }
}

private fun applyLightSystemBars(window: Window, view: View) {
    WindowInsetsControllerCompat(window, view).apply {
        isAppearanceLightStatusBars = true
        isAppearanceLightNavigationBars = true
    }
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
        window.isNavigationBarContrastEnforced = false
    }
}
