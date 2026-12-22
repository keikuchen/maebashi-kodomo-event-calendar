package jp.maebashi.kosodate

import android.content.Intent
import android.graphics.Color
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import jp.maebashi.kosodate.data.AndroidEventCacheStorage
import jp.maebashi.kosodate.data.AndroidUserStateStorage
import jp.maebashi.kosodate.data.KosodateRepositoryImpl
import jp.maebashi.kosodate.data.KtorEventRemoteDataSource
import jp.maebashi.kosodate.platform.AndroidExternalUrlLauncher
import jp.maebashi.kosodate.platform.AndroidLocalNotificationScheduler
import jp.maebashi.kosodate.platform.provideAndroidDebugSeedProvider
import jp.maebashi.kosodate.platform.provideAndroidDevRemoteDataSource
import jp.maebashi.kosodate.ui.MaebashiKosodateApp

/**
 * Android エントリポイント Activity
 */
class MainActivity : ComponentActivity() {
    private var pendingNotificationEventId by mutableStateOf<String?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // アプリはライトテーマ固定のため、端末がダークモードでもシステムバーの文字・アイコンを常に黒にする
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.light(
                scrim = Color.TRANSPARENT,
                darkScrim = Color.TRANSPARENT,
            ),
            navigationBarStyle = SystemBarStyle.light(
                scrim = Color.TRANSPARENT,
                darkScrim = Color.TRANSPARENT,
            ),
        )
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            window.isNavigationBarContrastEnforced = false
        }

        pendingNotificationEventId = extractNotificationEventId(intent)

        val appContext = applicationContext
        setContent {
            val notificationScheduler = remember {
                AndroidLocalNotificationScheduler(appContext)
            }
            val urlLauncher = remember {
                AndroidExternalUrlLauncher(appContext)
            }
            val repository = remember {
                KosodateRepositoryImpl(
                    notificationScheduler = notificationScheduler,
                    remoteDataSource = KtorEventRemoteDataSource(),
                    devRemoteDataSource = provideAndroidDevRemoteDataSource(),
                    debugSeedProvider = provideAndroidDebugSeedProvider(),
                    cacheStorage = AndroidEventCacheStorage(appContext),
                    userStateStorage = AndroidUserStateStorage(appContext),
                )
            }

            MaebashiKosodateApp(
                repository = repository,
                urlLauncher = urlLauncher,
                pendingNotificationEventId = pendingNotificationEventId,
                onConsumeNotificationEvent = { pendingNotificationEventId = null },
            )
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        extractNotificationEventId(intent)?.let { eventId ->
            pendingNotificationEventId = eventId
        }
    }

    private fun extractNotificationEventId(intent: Intent?): String? =
        intent?.getStringExtra(AndroidLocalNotificationScheduler.EXTRA_EVENT_ID)
            ?.takeIf { it.isNotBlank() }
}
