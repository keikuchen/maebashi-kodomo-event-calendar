package jp.maebashi.kosodate.platform

import android.app.Activity
import android.app.Application
import android.content.Intent
import android.graphics.Color
import android.os.Build
import android.os.Bundle
import android.view.View
import android.view.ViewGroup
import android.widget.ListView
import android.widget.ScrollView
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.enableEdgeToEdge
import androidx.appcompat.app.AppCompatActivity
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.platform.LocalContext
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import com.google.android.gms.oss.licenses.OssLicensesActivity
import com.google.android.gms.oss.licenses.OssLicensesMenuActivity

private object OssLicensesEdgeToEdgeInstaller {
    private var registered = false

    fun ensureRegistered(application: Application) {
        if (registered) return
        registered = true

        application.registerActivityLifecycleCallbacks(
            object : Application.ActivityLifecycleCallbacks {
                override fun onActivityCreated(activity: Activity, savedInstanceState: Bundle?) {
                    if (activity !is OssLicensesMenuActivity && activity !is OssLicensesActivity) {
                        return
                    }
                    configureEdgeToEdge(activity)
                }

                override fun onActivityStarted(activity: Activity) {
                    if (activity !is OssLicensesMenuActivity && activity !is OssLicensesActivity) {
                        return
                    }
                    ViewCompat.requestApplyInsets(activity.window.decorView)
                }

                override fun onActivityResumed(activity: Activity) = Unit
                override fun onActivityPaused(activity: Activity) = Unit
                override fun onActivityStopped(activity: Activity) = Unit
                override fun onActivitySaveInstanceState(activity: Activity, outState: Bundle) = Unit
                override fun onActivityDestroyed(activity: Activity) = Unit
            }
        )
    }

    private fun configureEdgeToEdge(activity: Activity) {
        val window = activity.window
        if (activity is ComponentActivity) {
            activity.enableEdgeToEdge(
                statusBarStyle = SystemBarStyle.light(
                    scrim = Color.TRANSPARENT,
                    darkScrim = Color.TRANSPARENT,
                ),
                navigationBarStyle = SystemBarStyle.light(
                    scrim = Color.TRANSPARENT,
                    darkScrim = Color.TRANSPARENT,
                ),
            )
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            window.isNavigationBarContrastEnforced = false
        }

        // onCreate 完了後に action_bar_root と内部スクロールビューへインセットを適用する
        window.decorView.post {
            (activity as? AppCompatActivity)?.supportActionBar?.elevation = 0f

            val actionBarRoot = activity.findViewById<View>(androidx.appcompat.R.id.action_bar_root)
                ?: activity.findViewById<View>(android.R.id.content)
                ?: return@post

            val contentRoot = activity.findViewById<ViewGroup>(android.R.id.content)

            ViewCompat.setOnApplyWindowInsetsListener(actionBarRoot) { view, windowInsets ->
                val bars = windowInsets.getInsets(
                    WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout()
                )
                // ステータスバー背後を白背景で保ちつつ、ActionBar＋コンテンツ全体をステータスバー直下から配置
                // 子の ActionBarOverlayLayout 側で top インセットが二重適用されないよう CONSUMED を返す
                view.setPadding(bars.left, bars.top, bars.right, 0)

                // リスト／本文スクロールビューはナビゲーションバー背後まで透過描画しつつ末尾余白を確保
                val scrollable = contentRoot?.let { findScrollableChild(it) }
                if (scrollable != null) {
                    if (scrollable is ViewGroup) {
                        scrollable.clipToPadding = false
                    }
                    scrollable.setPadding(
                        scrollable.paddingLeft,
                        scrollable.paddingTop,
                        scrollable.paddingRight,
                        bars.bottom,
                    )
                } else {
                    view.setPadding(bars.left, bars.top, bars.right, bars.bottom)
                }

                WindowInsetsCompat.CONSUMED
            }
            ViewCompat.requestApplyInsets(actionBarRoot)
        }
    }

    private fun findScrollableChild(root: ViewGroup): View? {
        for (index in 0 until root.childCount) {
            val child = root.getChildAt(index)
            if (child is ListView || child is ScrollView) {
                return child
            }
            if (child is ViewGroup) {
                val found = findScrollableChild(child)
                if (found != null) return found
            }
        }
        return null
    }
}

@Composable
actual fun rememberOpenOssLicensesAction(): () -> Unit {
    val context = LocalContext.current
    return remember(context) {
        {
            (context.applicationContext as? Application)?.let { app ->
                OssLicensesEdgeToEdgeInstaller.ensureRegistered(app)
            }
            OssLicensesMenuActivity.setActivityTitle("オープンソースライセンス")
            val intent = Intent(context, OssLicensesMenuActivity::class.java)
            context.startActivity(intent)
        }
    }
}
