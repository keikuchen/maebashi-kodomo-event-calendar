package jp.maebashi.kosodate.ui.settings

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
import androidx.compose.material.icons.automirrored.rounded.KeyboardArrowRight
import androidx.compose.material.icons.outlined.Code
import androidx.compose.material.icons.outlined.Description
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.RadioButton
import androidx.compose.material3.RadioButtonDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import jp.maebashi.kosodate.domain.model.EventDataSourceMode
import jp.maebashi.kosodate.platform.rememberOpenOssLicensesAction
import jp.maebashi.kosodate.ui.theme.KosodateColors
import jp.maebashi.kosodate.ui.viewmodel.KosodateUiState

@Composable
internal fun OssLicensesSectionCard() {
    val openOssLicenses = rememberOpenOssLicensesAction()

    // 4. アプリ情報・オープンソースライセンスセクション
    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = KosodateColors.Surface),
        elevation = CardDefaults.cardElevation(defaultElevation = 1.dp),
        shape = RoundedCornerShape(14.dp),
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(14.dp))
                .clickable(onClick = openOssLicenses)
                .padding(horizontal = 16.dp, vertical = 14.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Icon(
                        imageVector = Icons.Outlined.Description,
                        contentDescription = null,
                        tint = KosodateColors.Primary,
                        modifier = Modifier.size(18.dp),
                    )
                    Text(
                        text = "オープンソースライセンス",
                        fontSize = 14.sp,
                        lineHeight = 18.sp,
                        fontWeight = FontWeight.SemiBold,
                        color = KosodateColors.TextPrimary,
                    )
                }
                Spacer(modifier = Modifier.height(4.dp))
                Text(
                    text = "本アプリで使用しているオープンソースソフトウェアのライセンス情報を表示します",
                    fontSize = 12.sp,
                    color = KosodateColors.TextSecondary,
                    lineHeight = 17.sp,
                )
            }
            Icon(
                imageVector = Icons.AutoMirrored.Rounded.KeyboardArrowRight,
                contentDescription = null,
                tint = KosodateColors.TextSecondary,
                modifier = Modifier
                    .padding(start = 8.dp)
                    .size(22.dp),
            )
        }
    }
}

@Composable
internal fun DeveloperMenuSectionCard(
    uiState: KosodateUiState,
    onSelectDataSourceMode: (EventDataSourceMode) -> Unit,
    onForceRefreshEvents: () -> Unit,
) {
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
                    imageVector = Icons.Outlined.Code,
                    contentDescription = null,
                    tint = KosodateColors.Secondary,
                    modifier = Modifier.size(20.dp),
                )
                Text(
                    text = "開発者メニュー（Debug限定）",
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.Bold,
                    color = KosodateColors.TextPrimary,
                )
            }
            Spacer(modifier = Modifier.height(4.dp))
            Text(
                text = "データ取得先を切り替えられます（本番リリースビルドでは表示されません）。",
                fontSize = 12.sp,
                color = KosodateColors.TextSecondary,
                lineHeight = 17.sp,
            )
            Spacer(modifier = Modifier.height(10.dp))

            val options = listOf(
                Triple(
                    EventDataSourceMode.DEV_BRANCH,
                    "検証データ（data-dev）",
                    "開発ブランチで更新した実データ（Debug既定）",
                ),
                Triple(
                    EventDataSourceMode.PRODUCTION,
                    "本番データ（data）",
                    "通常運用の実データ",
                ),
                Triple(
                    EventDataSourceMode.SEED,
                    "テスト用シード",
                    "端末の今日・明日基準のテスト用データ",
                ),
            )

            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                options.forEach { (mode, title, subtitle) ->
                    val selected = uiState.dataSourceMode == mode
                    Surface(
                        color = if (selected) KosodateColors.PrimaryContainer else KosodateColors.Background,
                        shape = RoundedCornerShape(10.dp),
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(10.dp))
                            .clickable { onSelectDataSourceMode(mode) },
                    ) {
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(horizontal = 10.dp, vertical = 8.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            RadioButton(
                                selected = selected,
                                onClick = { onSelectDataSourceMode(mode) },
                                colors = RadioButtonDefaults.colors(
                                    selectedColor = KosodateColors.Primary,
                                    unselectedColor = KosodateColors.TextSecondary,
                                ),
                            )
                            Spacer(modifier = Modifier.width(6.dp))
                            Column(modifier = Modifier.weight(1f)) {
                                Text(
                                    text = title,
                                    fontSize = 14.sp,
                                    lineHeight = 18.sp,
                                    fontWeight = FontWeight.SemiBold,
                                    color = KosodateColors.TextPrimary,
                                )
                                Text(
                                    text = subtitle,
                                    fontSize = 12.sp,
                                    lineHeight = 16.sp,
                                    color = KosodateColors.TextSecondary,
                                )
                            }
                        }
                    }
                }
            }

            Spacer(modifier = Modifier.height(10.dp))
            OutlinedButton(
                onClick = onForceRefreshEvents,
                enabled = !uiState.isLoading,
                modifier = Modifier.fillMaxWidth(),
                shape = RoundedCornerShape(10.dp),
            ) {
                Icon(
                    imageVector = Icons.Rounded.Refresh,
                    contentDescription = null,
                    tint = KosodateColors.Primary,
                    modifier = Modifier.size(16.dp),
                )
                Spacer(modifier = Modifier.width(6.dp))
                Text(
                    text = if (uiState.isLoading) "取得中..." else "選択中のソースから今すぐ再取得",
                    fontSize = 13.sp,
                    fontWeight = FontWeight.SemiBold,
                    color = KosodateColors.Primary,
                )
            }
        }
    }
}
