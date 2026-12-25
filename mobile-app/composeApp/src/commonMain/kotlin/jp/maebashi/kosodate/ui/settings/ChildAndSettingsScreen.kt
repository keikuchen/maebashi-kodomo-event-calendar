package jp.maebashi.kosodate.ui.settings

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import jp.maebashi.kosodate.domain.model.EventDataSourceMode
import jp.maebashi.kosodate.ui.theme.KosodateColors
import jp.maebashi.kosodate.ui.viewmodel.KosodateUiState

/**
 * 子どものプロフィール管理＆対象年齢フィルタ・前日プッシュ通知設定画面
 *
 * 【仕様ポイント】
 * - 性別入力は一切設けず、「ラベル名（最大6文字）」と「生年月日（OS標準の日付ピッカー）」のみでシンプルに登録可能
 * - 「＋ 子どもを追加」押下時は `ChildProfile.defaultLabelForOrder(children.size + 1)`（「第一子」「第二子」「第三子」…）を自動入力
 * - 「対象年齢が不明確なイベントも取得する」の Switch（ON/OFF）
 * - 「明日のイベントをプッシュ通知する（『行く・興味あり』のみ）」の Switch（ON/OFF）と通知時刻設定
 */
@Composable
fun ChildAndSettingsScreen(
    uiState: KosodateUiState,
    onBackToCalendar: () -> Unit,
    onSaveChild: (existingId: String?, label: String, birthDate: String, onSuccess: () -> Unit) -> Unit,
    onDeleteChild: (childId: String) -> Unit,
    onClearValidationMessage: () -> Unit,
    onToggleIncludeAmbiguousAge: (Boolean) -> Unit,
    onTogglePushEnabled: (Boolean) -> Unit,
    onUpdateNotificationTime: (hour: Int, minute: Int) -> Unit,
    onSelectDataSourceMode: (EventDataSourceMode) -> Unit = {},
    onForceRefreshEvents: () -> Unit = {},
    modifier: Modifier = Modifier,
) {
    Column(
        modifier = modifier
            .fillMaxSize()
            .background(KosodateColors.Background)
    ) {
        // 上部バー（ステータスバー背後まで拡張・シャドウなし）
        Surface(
            color = KosodateColors.Surface,
            shadowElevation = 0.dp,
        ) {
            Column(modifier = Modifier.fillMaxWidth()) {
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .statusBarsPadding()
                        .padding(horizontal = 8.dp, vertical = 4.dp),
                ) {
                    IconButton(
                        onClick = onBackToCalendar,
                        modifier = Modifier.align(Alignment.CenterStart),
                    ) {
                        Icon(
                            imageVector = Icons.AutoMirrored.Filled.ArrowBack,
                            contentDescription = "戻る",
                            tint = KosodateColors.TextPrimary,
                        )
                    }

                    Text(
                        text = "設定",
                        style = MaterialTheme.typography.titleMedium,
                        fontWeight = FontWeight.Bold,
                        color = KosodateColors.TextPrimary,
                        modifier = Modifier.align(Alignment.Center),
                    )
                }
                HorizontalDivider(color = KosodateColors.Divider)
            }
        }

        Column(
            modifier = Modifier
                .fillMaxSize()
                .imePadding()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 16.dp, vertical = 14.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            // 1. 子どもの登録・編集セクション
            ChildProfileSectionCard(
                uiState = uiState,
                onSaveChild = onSaveChild,
                onDeleteChild = onDeleteChild,
                onClearValidationMessage = onClearValidationMessage,
            )

            // 2. 対象年齢フィルタ設定セクション
            AgeFilterSectionCard(
                uiState = uiState,
                onToggleIncludeAmbiguousAge = onToggleIncludeAmbiguousAge,
            )

            // 3. 前日プッシュ通知設定セクション
            NotificationSettingsSectionCard(
                uiState = uiState,
                onTogglePushEnabled = onTogglePushEnabled,
                onUpdateNotificationTime = onUpdateNotificationTime,
            )

            // 4. アプリ情報・オープンソースライセンスセクション
            OssLicensesSectionCard()

            // 5. Debug ビルド限定：開発者メニュー（Release ビルドでは isDebugMenuAvailable が常に false）
            if (uiState.isDebugMenuAvailable) {
                DeveloperMenuSectionCard(
                    uiState = uiState,
                    onSelectDataSourceMode = onSelectDataSourceMode,
                    onForceRefreshEvents = onForceRefreshEvents,
                )
            }

            Spacer(modifier = Modifier.height(24.dp))
            Spacer(modifier = Modifier.navigationBarsPadding())
        }
    }
}
