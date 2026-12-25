package jp.maebashi.kosodate.ui.settings

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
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
import androidx.compose.material.icons.outlined.CalendarMonth
import androidx.compose.material.icons.outlined.ChildCare
import androidx.compose.material.icons.outlined.Delete
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.WarningAmber
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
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
import jp.maebashi.kosodate.platform.PlatformBirthDatePickerDialog
import jp.maebashi.kosodate.platform.PlatformLightSystemBarsForModal
import jp.maebashi.kosodate.ui.theme.KosodateColors
import jp.maebashi.kosodate.ui.viewmodel.KosodateUiState
import jp.maebashi.kosodate.ui.viewmodel.KosodateViewModel
import kotlinx.datetime.LocalDate

@Composable
internal fun ChildProfileSectionCard(
    uiState: KosodateUiState,
    onSaveChild: (existingId: String?, label: String, birthDate: String, onSuccess: () -> Unit) -> Unit,
    onDeleteChild: (childId: String) -> Unit,
    onClearValidationMessage: () -> Unit,
) {
    var isEditorOpen by remember { mutableStateOf(false) }
    var editingChildId by remember { mutableStateOf<String?>(null) }
    var labelInput by remember { mutableStateOf("") }
    var selectedBirthDate by remember { mutableStateOf(LocalDate(uiState.today.year - 1, 4, 1)) }
    var showBirthDatePicker by remember { mutableStateOf(false) }
    var pendingDeleteChild by remember { mutableStateOf<ChildProfile?>(null) }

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
