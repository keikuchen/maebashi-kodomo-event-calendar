package jp.maebashi.kosodate.platform

import androidx.compose.runtime.Composable
import kotlinx.datetime.LocalDate

/**
 * OS 標準の日付ピッカーを用いて生年月日を選択するダイアログ
 * - Android: android.app.DatePickerDialog
 * - iOS: UIDatePicker（ホイール形式・日本語ロケール）
 */
@Composable
expect fun PlatformBirthDatePickerDialog(
    initialDate: LocalDate,
    maxDate: LocalDate,
    onDateSelected: (LocalDate) -> Unit,
    onDismiss: () -> Unit,
)
