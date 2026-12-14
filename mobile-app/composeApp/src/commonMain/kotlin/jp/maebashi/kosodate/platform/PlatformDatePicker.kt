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

/**
 * OS 標準の時刻ピッカーを用いて前日通知の配信時刻を選択するダイアログ
 * - Android: android.app.TimePickerDialog（24時間表記）
 * - iOS: UIDatePicker（時刻ホイール形式・ネイティブボトムシート）
 */
@Composable
expect fun PlatformTimePickerDialog(
    initialHour: Int,
    initialMinute: Int,
    onTimeSelected: (hour: Int, minute: Int) -> Unit,
    onDismiss: () -> Unit,
)
