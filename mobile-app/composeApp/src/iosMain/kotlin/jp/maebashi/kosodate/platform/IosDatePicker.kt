package jp.maebashi.kosodate.platform

import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.UIKitView
import kotlinx.cinterop.ExperimentalForeignApi
import kotlinx.datetime.LocalDate
import platform.Foundation.NSCalendar
import platform.Foundation.NSCalendarIdentifierGregorian
import platform.Foundation.NSCalendarUnitDay
import platform.Foundation.NSCalendarUnitMonth
import platform.Foundation.NSCalendarUnitYear
import platform.Foundation.NSDate
import platform.Foundation.NSDateComponents
import platform.Foundation.NSLocale
import platform.UIKit.UIDatePicker
import platform.UIKit.UIDatePickerMode
import platform.UIKit.UIDatePickerStyle

@OptIn(ExperimentalForeignApi::class)
@Composable
actual fun PlatformBirthDatePickerDialog(
    initialDate: LocalDate,
    maxDate: LocalDate,
    onDateSelected: (LocalDate) -> Unit,
    onDismiss: () -> Unit,
) {
    val gregorianCalendar = remember {
        NSCalendar(calendarIdentifier = NSCalendarIdentifierGregorian)
    }
    val picker = remember(initialDate, maxDate) {
        UIDatePicker().apply {
            datePickerMode = UIDatePickerMode.UIDatePickerModeDate
            preferredDatePickerStyle = UIDatePickerStyle.UIDatePickerStyleWheels
            locale = NSLocale("ja_JP")
            calendar = gregorianCalendar
            localDateToNSDate(initialDate, gregorianCalendar)?.let { setDate(it, animated = false) }
            maximumDate = localDateToNSDate(maxDate, gregorianCalendar)
        }
    }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = {
            Text(
                text = "生年月日を選択",
                fontWeight = FontWeight.Bold,
            )
        },
        text = {
            UIKitView(
                factory = { picker },
                modifier = Modifier
                    .fillMaxWidth()
                    .height(216.dp),
            )
        },
        confirmButton = {
            TextButton(
                onClick = {
                    val selected = nsDateToLocalDate(picker.date, gregorianCalendar) ?: initialDate
                    onDateSelected(selected)
                },
            ) {
                Text(
                    text = "決定",
                    fontWeight = FontWeight.Bold,
                )
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) {
                Text("キャンセル")
            }
        },
    )
}

private fun localDateToNSDate(date: LocalDate, calendar: NSCalendar): NSDate? {
    val components = NSDateComponents().apply {
        year = date.year.toLong()
        month = date.monthNumber.toLong()
        day = date.dayOfMonth.toLong()
        hour = 12L
        minute = 0L
        second = 0L
    }
    return calendar.dateFromComponents(components)
}

private fun nsDateToLocalDate(date: NSDate, calendar: NSCalendar): LocalDate? {
    val units = NSCalendarUnitYear or NSCalendarUnitMonth or NSCalendarUnitDay
    val components = calendar.components(units, fromDate = date)
    val year = components.year.toInt()
    val month = components.month.toInt()
    val day = components.day.toInt()
    return runCatching { LocalDate(year, month, day) }.getOrNull()
}
