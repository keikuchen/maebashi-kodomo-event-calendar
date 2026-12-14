package jp.maebashi.kosodate

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.remember
import jp.maebashi.kosodate.data.KosodateRepositoryImpl
import jp.maebashi.kosodate.platform.AndroidExternalUrlLauncher
import jp.maebashi.kosodate.platform.AndroidLocalNotificationScheduler
import jp.maebashi.kosodate.ui.MaebashiKosodateApp

/**
 * Android エントリポイント Activity
 */
class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()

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
                )
            }

            MaebashiKosodateApp(
                repository = repository,
                urlLauncher = urlLauncher,
            )
        }
    }
}
