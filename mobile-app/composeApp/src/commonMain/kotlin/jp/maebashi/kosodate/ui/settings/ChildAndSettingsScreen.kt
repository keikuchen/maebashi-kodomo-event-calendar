package jp.maebashi.kosodate.ui.settings

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.rounded.KeyboardArrowRight
import androidx.compose.material.icons.outlined.CalendarMonth
import androidx.compose.material.icons.outlined.ChildCare
import androidx.compose.material.icons.outlined.Code
import androidx.compose.material.icons.outlined.Delete
import androidx.compose.material.icons.outlined.Description
import androidx.compose.material.icons.outlined.FilterAlt
import androidx.compose.material.icons.outlined.Notifications
import androidx.compose.material.icons.outlined.Schedule
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material.icons.rounded.WarningAmber
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.RadioButtonDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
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
import jp.maebashi.kosodate.domain.model.ChildProfile
import jp.maebashi.kosodate.domain.model.EventDataSourceMode
import jp.maebashi.kosodate.platform.PlatformBirthDatePickerDialog
import jp.maebashi.kosodate.platform.PlatformLightSystemBarsForModal
import jp.maebashi.kosodate.platform.PlatformTimePickerDialog
import jp.maebashi.kosodate.platform.rememberOpenOssLicensesAction
import jp.maebashi.kosodate.platform.rememberRequestNotificationPermissionAction
import jp.maebashi.kosodate.ui.theme.KosodateColors
import jp.maebashi.kosodate.ui.viewmodel.KosodateUiState
import jp.maebashi.kosodate.ui.viewmodel.KosodateViewModel
import kotlinx.datetime.LocalDate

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
    var isEditorOpen by remember { mutableStateOf(false) }
    var editingChildId by remember { mutableStateOf<String?>(null) }
    var labelInput by remember { mutableStateOf("") }
    var selectedBirthDate by remember { mutableStateOf(LocalDate(uiState.today.year - 1, 4, 1)) }
    var showBirthDatePicker by remember { mutableStateOf(false) }
    var showNotificationTimePicker by remember { mutableStateOf(false) }
    var pendingDeleteChild by remember { mutableStateOf<ChildProfile?>(null) }
    val openOssLicenses = rememberOpenOssLicensesAction()
    val requestNotificationPermission = rememberRequestNotificationPermissionAction()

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
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Row(
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(8.dp),
                            ) {
                                Icon(
                                    imageVector = Icons.Outlined.ChildCare,
                                    contentDescription = null,
                                    tint = KosodateColors.Primary,
                                    modifier = Modifier.size(20.dp),
                                )
                                Text(
                                    text = "子どもの情報",
                                    style = MaterialTheme.typography.titleMedium,
                                    fontWeight = FontWeight.Bold,
                                    color = KosodateColors.TextPrimary,
                                )
                            }
                            Spacer(modifier = Modifier.height(2.dp))
                            Text(
                                text = "生年月日から月齢を計算し、対象イベントやカード上の「第一子」等のバッジを自動表示します。",
                                fontSize = 12.sp,
                                color = KosodateColors.TextSecondary,
                                lineHeight = 17.sp,
                            )
                        }
                    }

                    Spacer(modifier = Modifier.height(12.dp))

                    if (uiState.children.isEmpty()) {
                        Surface(
                            color = KosodateColors.SurfaceVariant,
                            shape = RoundedCornerShape(10.dp),
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Text(
                                text = "まだ子どもが登録されていません。「子どもを追加」から登録すると、月齢に合ったイベントを絞り込めます。",
                                fontSize = 12.sp,
                                color = KosodateColors.TextSecondary,
                                modifier = Modifier.padding(12.dp),
                            )
                        }
                    } else {
                        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            uiState.children.forEach { child ->
                                val ageLabel = KosodateViewModel.formatChildAgeLabel(
                                    birthDate = child.birthDate,
                                    referenceDate = uiState.today,
                                )
                                RegisteredChildRow(
                                    child = child,
                                    ageText = ageLabel,
                                    onEdit = {
                                        onClearValidationMessage()
                                        editingChildId = child.id
                                        labelInput = child.label
                                        selectedBirthDate = child.birthDate
                                        isEditorOpen = true
                                    },
                                )
                            }
                        }
                    }

                    Spacer(modifier = Modifier.height(12.dp))

                    if (!isEditorOpen) {
                        Button(
                            onClick = {
                                onClearValidationMessage()
                                editingChildId = null
                                // 登録順に応じたデフォルトラベル（「第一子」「第二子」「第三子」…）を自動セット
                                labelInput = ChildProfile.defaultLabelForOrder(uiState.children.size + 1)
                                selectedBirthDate = LocalDate(uiState.today.year - 1, 4, 1)
                                isEditorOpen = true
                            },
                            modifier = Modifier.fillMaxWidth(),
                            shape = RoundedCornerShape(10.dp),
                            colors = ButtonDefaults.buttonColors(
                                containerColor = KosodateColors.Primary,
                                contentColor = KosodateColors.OnPrimary,
                            ),
                        ) {
                            Icon(
                                imageVector = Icons.Rounded.Add,
                                contentDescription = null,
                                modifier = Modifier.size(18.dp),
                            )
                            Spacer(modifier = Modifier.width(4.dp))
                            Text(
                                text = "子どもを追加",
                                fontSize = 14.sp,
                                lineHeight = 18.sp,
                                fontWeight = FontWeight.Bold,
                            )
                        }
                    } else {
                        ChildProfileEditorForm(
                            isEditingExisting = editingChildId != null,
                            labelInput = labelInput,
                            birthDate = selectedBirthDate,
                            validationMessage = uiState.validationMessage,
                            onLabelChange = { newText ->
                                onClearValidationMessage()
                                labelInput = newText
                            },
                            onOpenBirthDatePicker = {
                                onClearValidationMessage()
                                showBirthDatePicker = true
                            },
                            onDelete = editingChildId?.let { targetId ->
                                uiState.children.firstOrNull { it.id == targetId }?.let { targetChild ->
                                    {
                                        pendingDeleteChild = targetChild
                                    }
                                }
                            },
                            onCancel = {
                                onClearValidationMessage()
                                isEditorOpen = false
                            },
                            onSave = {
                                onSaveChild(editingChildId, labelInput, selectedBirthDate.toString()) {
                                    isEditorOpen = false
                                }
                            },
                        )

                        if (showBirthDatePicker) {
                            PlatformBirthDatePickerDialog(
                                initialDate = selectedBirthDate,
                                maxDate = uiState.today,
                                onDateSelected = { pickedDate ->
                                    selectedBirthDate = pickedDate
                                    showBirthDatePicker = false
                                },
                                onDismiss = {
                                    showBirthDatePicker = false
                                },
                            )
                        }

                        pendingDeleteChild?.let { targetChild ->
                            AlertDialog(
                                onDismissRequest = { pendingDeleteChild = null },
                                title = {
                                    PlatformLightSystemBarsForModal()
                                    Text(
                                        text = "子ども情報の削除",
                                        fontWeight = FontWeight.Bold,
                                    )
                                },
                                text = {
                                    Text(
                                        text = "「${targetChild.label}」の登録情報を削除してもよろしいですか？",
                                        fontSize = 14.sp,
                                    )
                                },
                                confirmButton = {
                                    TextButton(
                                        onClick = {
                                            onDeleteChild(targetChild.id)
                                            onClearValidationMessage()
                                            pendingDeleteChild = null
                                            editingChildId = null
                                            isEditorOpen = false
                                        },
                                    ) {
                                        Text(
                                            text = "削除する",
                                            color = KosodateColors.SundayRed,
                                            fontWeight = FontWeight.Bold,
                                        )
                                    }
                                },
                                dismissButton = {
                                    TextButton(
                                        onClick = { pendingDeleteChild = null },
                                    ) {
                                        Text("キャンセル")
                                    }
                                },
                            )
                        }
                    }
                }
            }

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

            // 5. Debug ビルド限定：開発者メニュー（Release ビルドでは isDebugMenuAvailable が常に false）
            if (uiState.isDebugMenuAvailable) {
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

            Spacer(modifier = Modifier.height(24.dp))
            Spacer(modifier = Modifier.navigationBarsPadding())
        }
    }
}

@Composable
private fun RegisteredChildRow(
    child: ChildProfile,
    ageText: String,
    onEdit: () -> Unit,
) {
    Surface(
        color = KosodateColors.Background,
        shape = RoundedCornerShape(10.dp),
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(10.dp))
            .clickable(onClick = onEdit),
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 12.dp, vertical = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Surface(
                        color = KosodateColors.ChildBadgeBg,
                        shape = RoundedCornerShape(6.dp),
                    ) {
                        Text(
                            text = child.label,
                            color = KosodateColors.ChildBadgeText,
                            fontSize = 13.sp,
                            lineHeight = 16.sp,
                            fontWeight = FontWeight.Bold,
                            modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp),
                        )
                    }
                    Spacer(modifier = Modifier.width(8.dp))
                    Text(
                        text = ageText,
                        fontSize = 14.sp,
                        lineHeight = 18.sp,
                        fontWeight = FontWeight.Bold,
                        color = KosodateColors.TextPrimary,
                    )
                }
                Spacer(modifier = Modifier.height(2.dp))
                Text(
                    text = "生年月日: ${formatJapaneseDate(child.birthDate)}",
                    fontSize = 12.sp,
                    color = KosodateColors.TextSecondary,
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
private fun ChildProfileEditorForm(
    isEditingExisting: Boolean,
    labelInput: String,
    birthDate: LocalDate,
    validationMessage: String?,
    onLabelChange: (String) -> Unit,
    onOpenBirthDatePicker: () -> Unit,
    onDelete: (() -> Unit)?,
    onCancel: () -> Unit,
    onSave: () -> Unit,
) {
    val trimmedCount = labelInput.trim().length
    val isOverLimit = trimmedCount > ChildProfile.MAX_LABEL_LENGTH

    Surface(
        color = KosodateColors.PrimaryContainer.copy(alpha = 0.35f),
        shape = RoundedCornerShape(12.dp),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(14.dp)
        ) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .height(32.dp),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(
                    text = if (isEditingExisting) "子ども情報の編集" else "子どもの新規追加",
                    fontSize = 14.sp,
                    lineHeight = 18.sp,
                    fontWeight = FontWeight.Bold,
                    color = KosodateColors.TextPrimary,
                )

                if (isEditingExisting && onDelete != null) {
                    Row(
                        modifier = Modifier
                            .clip(RoundedCornerShape(6.dp))
                            .clickable(onClick = onDelete)
                            .padding(horizontal = 8.dp, vertical = 6.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(4.dp),
                    ) {
                        Icon(
                            imageVector = Icons.Outlined.Delete,
                            contentDescription = null,
                            tint = KosodateColors.SundayRed,
                            modifier = Modifier.size(16.dp),
                        )
                        Text(
                            text = "削除",
                            fontSize = 13.sp,
                            lineHeight = 16.sp,
                            color = KosodateColors.SundayRed,
                            fontWeight = FontWeight.SemiBold,
                            maxLines = 1,
                            softWrap = false,
                        )
                    }
                }
            }

            Spacer(modifier = Modifier.height(10.dp))

            OutlinedTextField(
                value = labelInput,
                onValueChange = onLabelChange,
                modifier = Modifier.fillMaxWidth(),
                singleLine = true,
                isError = isOverLimit,
                label = {
                    Text("ラベル名（最大${ChildProfile.MAX_LABEL_LENGTH}文字）")
                },
                supportingText = {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Text(
                            text = "例: 第一子、第二子、たろう、長女",
                            fontSize = 11.sp,
                        )
                        Text(
                            text = "${trimmedCount}/${ChildProfile.MAX_LABEL_LENGTH}文字",
                            fontSize = 11.sp,
                            fontWeight = FontWeight.Bold,
                            color = if (isOverLimit) KosodateColors.SundayRed else KosodateColors.TextSecondary,
                        )
                    }
                },
            )

            Spacer(modifier = Modifier.height(8.dp))

            Text(
                text = "生年月日",
                fontSize = 12.sp,
                fontWeight = FontWeight.SemiBold,
                color = KosodateColors.TextSecondary,
            )
            Spacer(modifier = Modifier.height(4.dp))
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(8.dp))
                    .background(KosodateColors.Surface)
                    .border(
                        width = 1.dp,
                        color = KosodateColors.Divider,
                        shape = RoundedCornerShape(8.dp),
                    )
                    .clickable(onClick = onOpenBirthDatePicker)
                    .padding(horizontal = 14.dp, vertical = 14.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Text(
                    text = formatJapaneseDate(birthDate),
                    fontSize = 15.sp,
                    lineHeight = 19.sp,
                    fontWeight = FontWeight.SemiBold,
                    color = KosodateColors.TextPrimary,
                )
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(4.dp),
                ) {
                    Icon(
                        imageVector = Icons.Outlined.CalendarMonth,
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

            if (!validationMessage.isNullOrBlank()) {
                Spacer(modifier = Modifier.height(6.dp))
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(4.dp),
                ) {
                    Icon(
                        imageVector = Icons.Rounded.WarningAmber,
                        contentDescription = null,
                        tint = KosodateColors.SundayRed,
                        modifier = Modifier.size(16.dp),
                    )
                    Text(
                        text = validationMessage,
                        fontSize = 12.sp,
                        lineHeight = 16.sp,
                        fontWeight = FontWeight.SemiBold,
                        color = KosodateColors.SundayRed,
                    )
                }
            }

            Spacer(modifier = Modifier.height(12.dp))

            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                OutlinedButton(
                    onClick = onCancel,
                    modifier = Modifier.weight(1f),
                    contentPadding = PaddingValues(horizontal = 12.dp, vertical = 10.dp),
                ) {
                    Text(
                        text = "キャンセル",
                        fontSize = 14.sp,
                        lineHeight = 18.sp,
                        maxLines = 1,
                        softWrap = false,
                    )
                }
                Button(
                    onClick = onSave,
                    modifier = Modifier.weight(1f),
                    contentPadding = PaddingValues(horizontal = 12.dp, vertical = 10.dp),
                    colors = ButtonDefaults.buttonColors(
                        containerColor = KosodateColors.Primary,
                        contentColor = KosodateColors.OnPrimary,
                    ),
                ) {
                    Text(
                        text = "保存する",
                        fontSize = 14.sp,
                        lineHeight = 18.sp,
                        fontWeight = FontWeight.Bold,
                        maxLines = 1,
                        softWrap = false,
                    )
                }
            }
        }
    }
}

private fun formatJapaneseDate(date: LocalDate): String =
    "${date.year}年${date.monthNumber}月${date.dayOfMonth}日"
