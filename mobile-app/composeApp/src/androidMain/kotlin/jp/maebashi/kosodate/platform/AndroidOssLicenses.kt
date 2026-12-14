package jp.maebashi.kosodate.platform

import android.content.Intent
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.platform.LocalContext
import com.google.android.gms.oss.licenses.OssLicensesMenuActivity

@Composable
actual fun rememberOpenOssLicensesAction(): () -> Unit {
    val context = LocalContext.current
    return remember(context) {
        {
            OssLicensesMenuActivity.setActivityTitle("オープンソースライセンス")
            val intent = Intent(context, OssLicensesMenuActivity::class.java)
            context.startActivity(intent)
        }
    }
}
