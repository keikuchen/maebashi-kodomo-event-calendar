package jp.maebashi.kosodate.ui.settings

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.FilterAlt
import androidx.compose.material.icons.outlined.Notifications
import androidx.compose.material.icons.outlined.Schedule
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import jp.maebashi.kosodate.platform.PlatformTimePickerDialog
import jp.maebashi.kosodate.platform.rememberRequestNotificationPermissionAction
import jp.maebashi.kosodate.ui.theme.KosodateColors
import jp.maebashi.kosodate.ui.viewmodel.KosodateUiState

@Composable
internal fun AgeFilterSectionCard(
    uiState: KosodateUiState,
    onToggleIncludeAmbiguousAge: (Boolean) -> Unit,
) {
    // 2. 対象年齢フィルタ設定セクション
    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = KosodateColors.Surface),
        elevation = CardDefaults.cardElevation(defaultElevation = 1.dp),
        shape = RoundedCornerShape(14.dp),
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(16.dp)
        ) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Icon(
                    imageVector = Icons.Outlined.FilterAlt,
                    contentDescription = null,
                    tint = KosodateColors.Primary,
                    modifier = Modifier.size(20.dp),
                )
                Text(
                    text = "対象年齢フィルタ",
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.Bold,
                    color = KosodateColors.TextPrimary,
                )
            }
            Spacer(modifier = Modifier.height(8.dp))

            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = "対象年齢が不明確なイベントも取得する",
                        fontSize = 14.sp,
                        fontWeight = FontWeight.SemiBold,
                        color = KosodateColors.TextPrimary,
                    )
                    Spacer(modifier = Modifier.height(2.dp))
                    Text(
                        text = "ONにすると、「どなたでも」「子育て世帯向け」など年齢・月齢が明記されていないイベントも「年齢指定なし」としてカレンダーに表示します。",
                        fontSize = 12.sp,
                        color = KosodateColors.TextSecondary,
                        lineHeight = 17.sp,
                    )
                }
                Spacer(modifier = Modifier.width(12.dp))
                Switch(
                    checked = uiState.settings.includeAmbiguousAge,
                    onCheckedChange = onToggleIncludeAmbiguousAge,
                    colors = SwitchDefaults.colors(
                        checkedThumbColor = KosodateColors.OnPrimary,
                        checkedTrackColor = KosodateColors.Primary,
                    ),
                )
            }
        }
    }
}

@Composable
internal fun NotificationSettingsSectionCard(
    uiState: KosodateUiState,
    onTogglePushEnabled: (Boolean) -> Unit,
    onUpdateNotificationTime: (hour: Int, minute: Int) -> Unit,
) {
    var showNotificationTimePicker by remember { mutableStateOf(false) }
    val requestNotificationPermission = rememberRequestNotificationPermissionAction()

    // 3. 前日プッシュ通知設定セクション
    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = KosodateColors.Surface),
        elevation = CardDefaults.cardElevation(defaultElevation = 1.dp),
        shape = RoundedCornerShape(14.dp),
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(16.dp)
        ) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Icon(
                    imageVector = Icons.Outlined.Notifications,
                    contentDescription = null,
                    tint = KosodateColors.Primary,
                    modifier = Modifier.size(20.dp),
                )
                Text(
                    text = "前日プッシュ通知",
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.Bold,
                    color = KosodateColors.TextPrimary,
                )
            }
            Spacer(modifier = Modifier.height(8.dp))

            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = "明日のイベントをプッシュ通知する",
                        fontSize = 14.sp,
                        fontWeight = FontWeight.SemiBold,
                        color = KosodateColors.TextPrimary,
                    )
                    Spacer(modifier = Modifier.height(2.dp))
                    Text(
                        text = "※「行く」または「興味あり」にチェックしたイベントのみ、開催前日に通知します（未設定・行かないイベントは通知されません）。",
                        fontSize = 12.sp,
                        color = KosodateColors.TextSecondary,
                        lineHeight = 17.sp,
                    )
                }
                Spacer(modifier = Modifier.width(12.dp))
                Switch(
                    checked = uiState.settings.pushEnabled,
                    onCheckedChange = { enabled ->
                        if (enabled) {
                            requestNotificationPermission()
                        }
                        onTogglePushEnabled(enabled)
                    },
                    colors = SwitchDefaults.colors(
                        checkedThumbColor = KosodateColors.OnPrimary,
                        checkedTrackColor = KosodateColors.Primary,
                    ),
                )
            }

            if (uiState.settings.pushEnabled) {
                Spacer(modifier = Modifier.height(12.dp))
                HorizontalDivider(color = KosodateColors.Divider)
                Spacer(modifier = Modifier.height(12.dp))

                val formattedTime = "${uiState.settings.notifyHour.toString().padStart(2, '0')}:${uiState.settings.notifyMinute.toString().padStart(2, '0')}"

                Text(
                    text = "前日通知の配信時刻",
                    fontSize = 13.sp,
                    fontWeight = FontWeight.SemiBold,
                    color = KosodateColors.TextPrimary,
                )
                Spacer(modifier = Modifier.height(6.dp))

                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(8.dp))
                        .background(KosodateColors.Background)
                        .border(
                            width = 1.dp,
                            color = KosodateColors.Divider,
                            shape = RoundedCornerShape(8.dp),
                        )
                        .clickable { showNotificationTimePicker = true }
                        .padding(horizontal = 14.dp, vertical = 12.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Text(
                        text = formattedTime,
                        fontSize = 16.sp,
                        lineHeight = 20.sp,
                        fontWeight = FontWeight.Bold,
                        color = KosodateColors.TextPrimary,
                    )
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(4.dp),
                    ) {
                        Icon(
                            imageVector = Icons.Outlined.Schedule,
                            contentDescription = null,
                            tint = KosodateColors.Primary,
                            modifier = Modifier.size(16.dp),
                        )
                        Text(
                            text = "選択する",
                            fontSize = 13.sp,
                            lineHeight = 16.sp,
                            fontWeight = FontWeight.SemiBold,
                            color = KosodateColors.Primary,
                        )
                    }
                }

                if (showNotificationTimePicker) {
                    PlatformTimePickerDialog(
                        initialHour = uiState.settings.notifyHour,
                        initialMinute = uiState.settings.notifyMinute,
                        onTimeSelected = { hour, minute ->
                            onUpdateNotificationTime(hour, minute)
                            showNotificationTimePicker = false
                        },
                        onDismiss = {
                            showNotificationTimePicker = false
                        },
                    )
                }
            }
        }
    }
}
