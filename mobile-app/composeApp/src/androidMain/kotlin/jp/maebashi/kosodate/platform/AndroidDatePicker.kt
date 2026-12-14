package jp.maebashi.kosodate.platform

import android.app.DatePickerDialog
import android.app.TimePickerDialog
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.ui.platform.LocalContext
import kotlinx.datetime.LocalDate
import java.util.Calendar

@Composable
actual fun PlatformBirthDatePickerDialog(
    initialDate: LocalDate,
    maxDate: LocalDate,
    onDateSelected: (LocalDate) -> Unit,
    onDismiss: () -> Unit,
) {
    val context = LocalContext.current

    DisposableEffect(context, initialDate, maxDate) {
        var settled = false
        val dialog = DatePickerDialog(
            context,
            { _, year, monthZeroBased, dayOfMonth ->
                settled = true
                onDateSelected(LocalDate(year, monthZeroBased + 1, dayOfMonth))
            },
            initialDate.year,
            initialDate.monthNumber - 1,
            initialDate.dayOfMonth,
        ).apply {
            val maxCalendar = Calendar.getInstance().apply {
                set(Calendar.YEAR, maxDate.year)
                set(Calendar.MONTH, maxDate.monthNumber - 1)
                set(Calendar.DAY_OF_MONTH, maxDate.dayOfMonth)
                set(Calendar.HOUR_OF_DAY, 23)
                set(Calendar.MINUTE, 59)
                set(Calendar.SECOND, 59)
                set(Calendar.MILLISECOND, 999)
            }
            datePicker.maxDate = maxCalendar.timeInMillis
            setOnCancelListener {
                if (!settled) {
                    settled = true
                    onDismiss()
                }
            }
            setOnDismissListener {
                if (!settled) {
                    settled = true
                    onDismiss()
                }
            }
        }
        dialog.show()

        onDispose {
            if (dialog.isShowing) {
                dialog.dismiss()
            }
        }
    }
}

@Composable
actual fun PlatformTimePickerDialog(
    initialHour: Int,
    initialMinute: Int,
    onTimeSelected: (hour: Int, minute: Int) -> Unit,
    onDismiss: () -> Unit,
) {
    val context = LocalContext.current

    DisposableEffect(context, initialHour, initialMinute) {
        var settled = false
        val dialog = TimePickerDialog(
            context,
            { _, hourOfDay, minute ->
                settled = true
                onTimeSelected(hourOfDay, minute)
            },
            initialHour.coerceIn(0, 23),
            initialMinute.coerceIn(0, 59),
            true,
        ).apply {
            setOnCancelListener {
                if (!settled) {
                    settled = true
                    onDismiss()
                }
            }
            setOnDismissListener {
                if (!settled) {
                    settled = true
                    onDismiss()
                }
            }
        }
        dialog.show()

        onDispose {
            if (dialog.isShowing) {
                dialog.dismiss()
            }
        }
    }
}
