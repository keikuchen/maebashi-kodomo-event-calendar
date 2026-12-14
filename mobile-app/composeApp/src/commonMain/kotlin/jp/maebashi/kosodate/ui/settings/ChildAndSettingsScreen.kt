package jp.maebashi.kosodate.ui.settings

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import jp.maebashi.kosodate.domain.model.ChildProfile
import jp.maebashi.kosodate.ui.theme.KosodateColors
import jp.maebashi.kosodate.ui.viewmodel.KosodateUiState
import jp.maebashi.kosodate.ui.viewmodel.KosodateViewModel

/**
 * 子どものプロフィール管理＆対象年齢フィルタ・前日プッシュ通知設定画面
 *
 * 【仕様ポイント】
 * - 性別入力は一切設けず、「ラベル名（最大6文字）」と「生年月日（YYYY-MM-DD）」のみでシンプルに登録可能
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
    modifier: Modifier = Modifier,
) {
    var isEditorOpen by remember { mutableStateOf(false) }
    var editingChildId by remember { mutableStateOf<String?>(null) }
    var labelInput by remember { mutableStateOf("") }
    var birthDateInput by remember { mutableStateOf("") }

    Column(
        modifier = modifier
            .fillMaxSize()
            .background(KosodateColors.Background)
    ) {
        // 上部バー
        Surface(
            color = KosodateColors.Surface,
            shadowElevation = 2.dp,
        ) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 16.dp, vertical = 12.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                TextButton(
                    onClick = onBackToCalendar,
                    contentPadding = PaddingValues(horizontal = 8.dp, vertical = 4.dp),
                ) {
                    Text(
                        text = "◀ カレンダーへ戻る",
                        fontSize = 14.sp,
                        fontWeight = FontWeight.Bold,
                        color = KosodateColors.Primary,
                    )
                }

                Text(
                    text = "子ども・通知設定",
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.Bold,
                    color = KosodateColors.TextPrimary,
                )

                Spacer(modifier = Modifier.width(48.dp))
            }
        }

        Column(
            modifier = Modifier
                .fillMaxSize()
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
                            Text(
                                text = "👶 お子さまのプロフィール設定",
                                style = MaterialTheme.typography.titleMedium,
                                fontWeight = FontWeight.Bold,
                                color = KosodateColors.TextPrimary,
                            )
                            Spacer(modifier = Modifier.height(2.dp))
                            Text(
                                text = "生年月日から月齢を計算し、対象イベントやカード上の [第一子] 等のバッジを自動表示します（性別の入力は不要です）。",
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
                                text = "まだお子さまが登録されていません。「＋ 子どもを追加」から登録すると、月齢に合ったイベントを絞り込めます。",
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
                                        birthDateInput = child.birthDate.toString()
                                        isEditorOpen = true
                                    },
                                    onDelete = { onDeleteChild(child.id) },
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
                                birthDateInput = "${uiState.today.year - 1}-04-01"
                                isEditorOpen = true
                            },
                            modifier = Modifier.fillMaxWidth(),
                            shape = RoundedCornerShape(10.dp),
                            colors = ButtonDefaults.buttonColors(
                                containerColor = KosodateColors.Primary,
                                contentColor = KosodateColors.OnPrimary,
                            ),
                        ) {
                            val nextDefault = ChildProfile.defaultLabelForOrder(uiState.children.size + 1)
                            Text(
                                text = "＋ 子どもを追加（初期名: $nextDefault）",
                                fontSize = 14.sp,
                                fontWeight = FontWeight.Bold,
                            )
                        }
                    } else {
                        ChildProfileEditorForm(
                            isEditingExisting = editingChildId != null,
                            defaultSuggestedLabel = ChildProfile.defaultLabelForOrder(uiState.children.size + 1),
                            labelInput = labelInput,
                            birthDateInput = birthDateInput,
                            validationMessage = uiState.validationMessage,
                            onLabelChange = { newText ->
                                onClearValidationMessage()
                                labelInput = newText
                            },
                            onBirthDateChange = { newDateText ->
                                onClearValidationMessage()
                                birthDateInput = newDateText
                            },
                            onCancel = {
                                onClearValidationMessage()
                                isEditorOpen = false
                            },
                            onSave = {
                                onSaveChild(editingChildId, labelInput, birthDateInput) {
                                    isEditorOpen = false
                                }
                            },
                        )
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
                    Text(
                        text = "🔍 対象年齢フィルタ設定",
                        style = MaterialTheme.typography.titleMedium,
                        fontWeight = FontWeight.Bold,
                        color = KosodateColors.TextPrimary,
                    )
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
                                text = "ONにすると、「どなたでも」「子育て世帯向け」など年齢・月齢が明記されていないイベントも [年齢指定なし] としてカレンダーに表示します。",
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
                    Text(
                        text = "🔔 前日プッシュ通知設定",
                        style = MaterialTheme.typography.titleMedium,
                        fontWeight = FontWeight.Bold,
                        color = KosodateColors.TextPrimary,
                    )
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
                                text = "※「★行く」または「♥興味あり」にチェックしたイベントのみ、開催前日に通知します（未設定・行かないイベントは通知されません）。",
                                fontSize = 12.sp,
                                color = KosodateColors.TextSecondary,
                                lineHeight = 17.sp,
                            )
                        }
                        Spacer(modifier = Modifier.width(12.dp))
                        Switch(
                            checked = uiState.settings.pushEnabled,
                            onCheckedChange = onTogglePushEnabled,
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

                        Text(
                            text = "前日通知の配信時刻（現在: ${uiState.settings.notifyHour.toString().padStart(2, '0')}:${uiState.settings.notifyMinute.toString().padStart(2, '0')}）",
                            fontSize = 13.sp,
                            fontWeight = FontWeight.SemiBold,
                            color = KosodateColors.TextPrimary,
                        )
                        Spacer(modifier = Modifier.height(6.dp))

                        val presetHours = listOf(18, 19, 20, 21)
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                        ) {
                            presetHours.forEach { hour ->
                                val selected = uiState.settings.notifyHour == hour && uiState.settings.notifyMinute == 0
                                FilterChip(
                                    selected = selected,
                                    onClick = { onUpdateNotificationTime(hour, 0) },
                                    label = {
                                        Text(
                                            text = "${hour}:00",
                                            fontSize = 13.sp,
                                            fontWeight = if (selected) FontWeight.Bold else FontWeight.Normal,
                                        )
                                    },
                                    colors = FilterChipDefaults.filterChipColors(
                                        selectedContainerColor = KosodateColors.Primary,
                                        selectedLabelColor = KosodateColors.OnPrimary,
                                    ),
                                )
                            }
                        }
                    }
                }
            }

            Spacer(modifier = Modifier.height(24.dp))
        }
    }
}

@Composable
private fun RegisteredChildRow(
    child: ChildProfile,
    ageText: String,
    onEdit: () -> Unit,
    onDelete: () -> Unit,
) {
    Surface(
        color = KosodateColors.Background,
        shape = RoundedCornerShape(10.dp),
        modifier = Modifier.fillMaxWidth(),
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
                            text = "[${child.label}]",
                            color = KosodateColors.ChildBadgeText,
                            fontSize = 13.sp,
                            fontWeight = FontWeight.Bold,
                            modifier = Modifier.padding(horizontal = 8.dp, vertical = 2.dp),
                        )
                    }
                    Spacer(modifier = Modifier.width(8.dp))
                    Text(
                        text = ageText,
                        fontSize = 14.sp,
                        fontWeight = FontWeight.Bold,
                        color = KosodateColors.TextPrimary,
                    )
                }
                Spacer(modifier = Modifier.height(2.dp))
                Text(
                    text = "生年月日: ${child.birthDate}",
                    fontSize = 12.sp,
                    color = KosodateColors.TextSecondary,
                )
            }

            Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                TextButton(onClick = onEdit) {
                    Text(
                        text = "編集",
                        fontSize = 13.sp,
                        color = KosodateColors.Primary,
                        fontWeight = FontWeight.SemiBold,
                    )
                }
                TextButton(onClick = onDelete) {
                    Text(
                        text = "削除",
                        fontSize = 13.sp,
                        color = KosodateColors.SundayRed,
                    )
                }
            }
        }
    }
}

@Composable
private fun ChildProfileEditorForm(
    isEditingExisting: Boolean,
    defaultSuggestedLabel: String,
    labelInput: String,
    birthDateInput: String,
    validationMessage: String?,
    onLabelChange: (String) -> Unit,
    onBirthDateChange: (String) -> Unit,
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
            Text(
                text = if (isEditingExisting) "お子さま情報の編集" else "お子さまの新規追加",
                fontSize = 14.sp,
                fontWeight = FontWeight.Bold,
                color = KosodateColors.TextPrimary,
            )
            Spacer(modifier = Modifier.height(4.dp))
            Text(
                text = "初期設定の「$defaultSuggestedLabel」のまま保存しても、「たろう」「長男」「はな」などお好きな呼び名（最大${ChildProfile.MAX_LABEL_LENGTH}文字）に書き換えてもOKです。",
                fontSize = 12.sp,
                color = KosodateColors.TextSecondary,
                lineHeight = 16.sp,
            )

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

            OutlinedTextField(
                value = birthDateInput,
                onValueChange = onBirthDateChange,
                modifier = Modifier.fillMaxWidth(),
                singleLine = true,
                label = {
                    Text("生年月日（YYYY-MM-DD）")
                },
                supportingText = {
                    Text(
                        text = "例: 2023-06-15（ハイフン区切りで入力）",
                        fontSize = 11.sp,
                    )
                },
            )

            if (!validationMessage.isNullOrBlank()) {
                Spacer(modifier = Modifier.height(6.dp))
                Text(
                    text = "⚠ $validationMessage",
                    fontSize = 12.sp,
                    fontWeight = FontWeight.SemiBold,
                    color = KosodateColors.SundayRed,
                )
            }

            Spacer(modifier = Modifier.height(10.dp))

            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.End,
            ) {
                OutlinedButton(onClick = onCancel) {
                    Text("キャンセル")
                }
                Spacer(modifier = Modifier.width(8.dp))
                Button(
                    onClick = onSave,
                    colors = ButtonDefaults.buttonColors(
                        containerColor = KosodateColors.Primary,
                        contentColor = KosodateColors.OnPrimary,
                    ),
                ) {
                    Text(
                        text = "保存する",
                        fontWeight = FontWeight.Bold,
                    )
                }
            }
        }
    }
}
