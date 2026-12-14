package jp.maebashi.kosodate.platform

import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import platform.Foundation.NSURL
import platform.UIKit.UIApplication
import platform.UIKit.UIApplicationOpenSettingsURLString

@Composable
actual fun rememberOpenOssLicensesAction(): () -> Unit = remember {
    {
        val settingsUrl = NSURL.URLWithString(UIApplicationOpenSettingsURLString)
        if (settingsUrl != null) {
            UIApplication.sharedApplication.openURL(
                url = settingsUrl,
                options = emptyMap<Any?, Any>(),
                completionHandler = null,
            )
        }
    }
}
