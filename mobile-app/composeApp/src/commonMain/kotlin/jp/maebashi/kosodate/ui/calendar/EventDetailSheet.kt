package jp.maebashi.kosodate.ui.calendar

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.OpenInNew
import androidx.compose.material.icons.outlined.CalendarToday
import androidx.compose.material.icons.outlined.ChildCare
import androidx.compose.material.icons.outlined.EditCalendar
import androidx.compose.material.icons.outlined.Language
import androidx.compose.material.icons.outlined.LocationOn
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.LocalTextStyle
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.LineHeightStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import jp.maebashi.kosodate.domain.model.CalendarEventItem
import jp.maebashi.kosodate.domain.model.ParticipationStatus
import jp.maebashi.kosodate.platform.PlatformLightSystemBarsForModal
import jp.maebashi.kosodate.platform.rememberAddToCalendarAction
import jp.maebashi.kosodate.platform.rememberRequestNotificationPermissionAction
import jp.maebashi.kosodate.ui.theme.KosodateColors
import jp.maebashi.kosodate.ui.theme.visualStyle
import kotlinx.datetime.isoDayNumber

/**
 * イベントタップ時に表示する詳細ボトムシート
 * - イベント詳細情報（日時、会場・住所、対象年齢表記＋対象子どもバッジ、予約要否、5つの単一単語タグ、概要）
 * - 「行く」「興味あり」「行かない」の3ボタンセレクター（前日プッシュ通知仕様の注記つき）
 * - イベント主催者ページ（primarySourceUrl）および名寄せ統合された別媒体URL（subSourceUrls）を外部ブラウザで開くリンクボタン
 */
@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun EventDetailSheet(
    item: CalendarEventItem,
    onDismiss: () -> Unit,
    onToggleStatus: (String, ParticipationStatus) -> Unit,
    onOpenUrl: (String) -> Unit,
) {
    val sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    val addToCalendar = rememberAddToCalendarAction()
    val requestNotificationPermission = rememberRequestNotificationPermissionAction()
    val event = item.event
    val weekNames = listOf("月", "火", "水", "木", "金", "土", "日")
    val dayOfWeekLabel = weekNames[(event.eventDate.dayOfWeek.isoDayNumber - 1).coerceIn(0, 6)]

    ModalBottomSheet(
        onDismissRequest = onDismiss,
        modifier = Modifier.statusBarsPadding(),
        sheetState = sheetState,
        containerColor = KosodateColors.Surface,
        shape = RoundedCornerShape(topStart = 20.dp, topEnd = 20.dp),
    ) {
        PlatformLightSystemBarsForModal()
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 20.dp, vertical = 8.dp)
        ) {
            // 事前予約バッジ ＆ 5つの単一単語タグ
            FlowRow(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                verticalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                val reservationText = when (event.requiresReservation) {
                    true -> "要予約"
                    false -> "予約不要"
                    null -> "予約：公式ページ確認"
                }
                val reservationBg = when (event.requiresReservation) {
                    true -> Color(0xFFFDEBD0)
                    false -> Color(0xFFD5F5E3)
                    null -> KosodateColors.SurfaceVariant
                }
                val reservationTextColor = when (event.requiresReservation) {
                    true -> Color(0xFFB9770E)
                    false -> Color(0xFF1E8449)
                    null -> KosodateColors.TextSecondary
                }

                Surface(
                    color = reservationBg,
                    shape = RoundedCornerShape(8.dp),
                    modifier = Modifier.align(Alignment.CenterVertically),
                ) {
                    Text(
                        text = reservationText,
                        color = reservationTextColor,
                        fontSize = 12.sp,
                        lineHeight = 15.sp,
                        fontWeight = FontWeight.Bold,
                        modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp),
                    )
                }

                event.tags.forEach { tag ->
                    val style = tag.visualStyle()
                    Surface(
                        color = style.containerColor,
                        shape = RoundedCornerShape(8.dp),
                        modifier = Modifier.align(Alignment.CenterVertically),
                    ) {
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(4.dp),
                            modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp),
                        ) {
                            Icon(
                                imageVector = style.icon,
                                contentDescription = null,
                                tint = style.accentColor,
                                modifier = Modifier.size(14.dp),
                            )
                            Text(
                                text = tag.label,
                                color = style.accentColor,
                                fontSize = 12.sp,
                                lineHeight = 15.sp,
                                fontWeight = FontWeight.Bold,
                            )
                        }
                    }
                }
            }

            Spacer(modifier = Modifier.height(10.dp))

            // イベントタイトル
            Text(
                text = if (event.isCancelled) "【中止】${event.title}" else event.title,
                style = MaterialTheme.typography.titleLarge,
                fontWeight = FontWeight.Bold,
                color = if (event.isCancelled) KosodateColors.SundayRed else KosodateColors.TextPrimary,
            )

            Spacer(modifier = Modifier.height(12.dp))

            // 開催日時・会場・住所・対象年齢情報
            Surface(
                color = KosodateColors.Background,
                shape = RoundedCornerShape(12.dp),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(
                    modifier = Modifier.padding(14.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    DetailRow(
                        icon = Icons.Outlined.CalendarToday,
                        label = "日時",
                        value = "${event.eventDate.year}年${event.eventDate.monthNumber}月${event.eventDate.dayOfMonth}日($dayOfWeekLabel)  ${formatTimeRange(event.startTime, event.endTime)}",
                    )
                    DetailRow(
                        icon = Icons.Outlined.LocationOn,
                        label = "会場",
                        value = buildString {
                            append(event.venueName)
                            if (!event.address.isNullOrBlank()) {
                                append("（${event.address}）")
                            }
                        },
                    )
                    DetailRow(
                        icon = Icons.Outlined.ChildCare,
                        label = "対象",
                        value = event.targetAgeRawText.ifBlank {
                            if (event.isAgeAmbiguous) "年齢指定なし（どなたでも）" else "対象年齢指定あり"
                        },
                    )

                    // 対象の子どものラベルバッジ一覧（または年齢指定なしイベントのバッジ）
                    if (item.matchedChildLabels.isNotEmpty() || event.isAgeAmbiguous) {
                        FlowRow(
                            horizontalArrangement = Arrangement.spacedBy(6.dp),
                            verticalArrangement = Arrangement.spacedBy(6.dp),
                        ) {
                            if (item.matchedChildLabels.isNotEmpty()) {
                                item.matchedChildLabels.forEach { childLabel ->
                                    Surface(
                                        color = KosodateColors.ChildBadgeBg,
                                        shape = RoundedCornerShape(6.dp),
                                        modifier = Modifier.align(Alignment.CenterVertically),
                                    ) {
                                        Text(
                                            text = "対象: $childLabel",
                                            color = KosodateColors.ChildBadgeText,
                                            fontSize = 12.sp,
                                            lineHeight = 15.sp,
                                            fontWeight = FontWeight.Bold,
                                            modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp),
                                        )
                                    }
                                }
                            }
                            if (event.isAgeAmbiguous) {
                                Surface(
                                    color = KosodateColors.AmbiguousAgeBadgeBg,
                                    shape = RoundedCornerShape(6.dp),
                                    modifier = Modifier.align(Alignment.CenterVertically),
                                ) {
                                    Text(
                                        text = "年齢指定なし",
                                        color = KosodateColors.AmbiguousAgeBadgeText,
                                        fontSize = 12.sp,
                                        lineHeight = 15.sp,
                                        fontWeight = FontWeight.SemiBold,
                                        modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp),
                                    )
                                }
                            }
                        }
                    }
                }
            }

            // イベント概要
            if (event.summary.isNotBlank()) {
                Spacer(modifier = Modifier.height(14.dp))
                Text(
                    text = "イベント概要",
                    fontSize = 14.sp,
                    fontWeight = FontWeight.Bold,
                    color = KosodateColors.TextPrimary,
                )
                Spacer(modifier = Modifier.height(4.dp))
                Text(
                    text = event.summary,
                    fontSize = 14.sp,
                    color = KosodateColors.TextPrimary,
                    lineHeight = 20.sp,
                )
            }

            Spacer(modifier = Modifier.height(16.dp))
            HorizontalDivider(color = KosodateColors.Divider)
            Spacer(modifier = Modifier.height(14.dp))

            // 「行く」「興味あり」「行かない」の3ボタンセレクター
            Text(
                text = "参加ステータス（タップで切り替え）",
                fontSize = 14.sp,
                fontWeight = FontWeight.Bold,
                color = KosodateColors.TextPrimary,
            )
            Spacer(modifier = Modifier.height(8.dp))

            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                val selectableStatuses = listOf(
                    ParticipationStatus.GOING,
                    ParticipationStatus.INTERESTED,
                    ParticipationStatus.NOT_GOING,
                )
                selectableStatuses.forEach { targetStatus ->
                    val style = targetStatus.visualStyle()
                    val isSelected = item.status == targetStatus
                    OutlinedButton(
                        onClick = {
                            if (!isSelected && targetStatus.shouldNotifyDayBefore) {
                                requestNotificationPermission()
                            }
                            onToggleStatus(event.id, targetStatus)
                        },
                        modifier = Modifier.weight(1f),
                        shape = RoundedCornerShape(10.dp),
                        contentPadding = PaddingValues(vertical = 10.dp, horizontal = 4.dp),
                        border = BorderStroke(
                            width = if (isSelected) 2.dp else 1.dp,
                            color = if (isSelected) style.textColor else KosodateColors.Divider,
                        ),
                        colors = ButtonDefaults.outlinedButtonColors(
                            containerColor = if (isSelected) style.backgroundColor else KosodateColors.Surface,
                            contentColor = if (isSelected) style.textColor else KosodateColors.TextSecondary,
                        ),
                    ) {
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(4.dp),
                        ) {
                            style.icon?.let { statusIcon ->
                                Icon(
                                    imageVector = statusIcon,
                                    contentDescription = null,
                                    modifier = Modifier.size(16.dp),
                                )
                            }
                            Text(
                                text = style.label,
                                fontSize = 13.sp,
                                lineHeight = 16.sp,
                                maxLines = 1,
                                fontWeight = if (isSelected) FontWeight.Bold else FontWeight.Medium,
                            )
                        }
                    }
                }
            }

            Spacer(modifier = Modifier.height(8.dp))

            Text(
                text = "※『行く』『興味あり』にチェックしたイベントは、開催前日にプッシュ通知でお知らせします（未設定・行かないは通知されません）",
                fontSize = 11.sp,
                color = KosodateColors.TextSecondary,
                lineHeight = 16.sp,
            )

            Spacer(modifier = Modifier.height(16.dp))

            // 出典ページへの外部URLリンクボタン
            Button(
                onClick = { onOpenUrl(event.primarySourceUrl) },
                modifier = Modifier.fillMaxWidth(),
                shape = RoundedCornerShape(12.dp),
                colors = ButtonDefaults.buttonColors(
                    containerColor = KosodateColors.Primary,
                    contentColor = KosodateColors.OnPrimary,
                ),
                contentPadding = PaddingValues(vertical = 12.dp),
            ) {
                Icon(
                    imageVector = Icons.AutoMirrored.Rounded.OpenInNew,
                    contentDescription = null,
                    modifier = Modifier.size(18.dp),
                )
                Spacer(modifier = Modifier.width(6.dp))
                Text(
                    text = "出典ページを開く",
                    fontSize = 14.sp,
                    lineHeight = 18.sp,
                    fontWeight = FontWeight.Bold,
                )
            }

            // 関連リンク（主催者の公式Instagramや別媒体の掲載ページ等）を出典リンクの直下にまとめて表示
            if (event.subSourceUrls.isNotEmpty()) {
                Spacer(modifier = Modifier.height(10.dp))
                Text(
                    text = "関連リンク",
                    fontSize = 12.sp,
                    fontWeight = FontWeight.SemiBold,
                    color = KosodateColors.TextSecondary,
                )
                Spacer(modifier = Modifier.height(4.dp))
                val baseLabels = event.subSourceUrls.map { detectSubSourceBaseLabel(it) }
                val labelCounts = baseLabels.groupingBy { it }.eachCount()
                val seenPerLabel = mutableMapOf<String, Int>()
                event.subSourceUrls.forEachIndexed { index, subUrl ->
                    val baseLabel = baseLabels[index]
                    val occurrence = (seenPerLabel[baseLabel] ?: 0) + 1
                    seenPerLabel[baseLabel] = occurrence
                    val mediaLabel = if ((labelCounts[baseLabel] ?: 0) > 1) {
                        "$baseLabel（$occurrence）"
                    } else {
                        baseLabel
                    }
                    OutlinedButton(
                        onClick = { onOpenUrl(subUrl) },
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(vertical = 2.dp),
                        shape = RoundedCornerShape(10.dp),
                        border = BorderStroke(1.dp, KosodateColors.Divider),
                        colors = ButtonDefaults.outlinedButtonColors(
                            contentColor = KosodateColors.Primary,
                        ),
                    ) {
                        Icon(
                            imageVector = Icons.Outlined.Language,
                            contentDescription = null,
                            tint = KosodateColors.Primary,
                            modifier = Modifier.size(16.dp),
                        )
                        Spacer(modifier = Modifier.width(6.dp))
                        Text(
                            text = "${mediaLabel}を開く",
                            fontSize = 13.sp,
                            lineHeight = 17.sp,
                            color = KosodateColors.Primary,
                        )
                    }
                }
                Spacer(modifier = Modifier.height(10.dp))
                HorizontalDivider(color = KosodateColors.Divider)
                Spacer(modifier = Modifier.height(12.dp))
            } else {
                Spacer(modifier = Modifier.height(8.dp))
            }

            // OS標準カレンダー等へ予定を追加するボタン
            OutlinedButton(
                onClick = { addToCalendar(event) },
                modifier = Modifier.fillMaxWidth(),
                shape = RoundedCornerShape(12.dp),
                border = BorderStroke(1.dp, KosodateColors.Primary),
                colors = ButtonDefaults.outlinedButtonColors(
                    contentColor = KosodateColors.Primary,
                ),
                contentPadding = PaddingValues(vertical = 12.dp),
            ) {
                Icon(
                    imageVector = Icons.Outlined.EditCalendar,
                    contentDescription = null,
                    modifier = Modifier.size(18.dp),
                )
                Spacer(modifier = Modifier.width(6.dp))
                Text(
                    text = "カレンダーに追加",
                    fontSize = 14.sp,
                    lineHeight = 18.sp,
                    fontWeight = FontWeight.Bold,
                )
            }

            Spacer(modifier = Modifier.height(8.dp))

            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.End,
            ) {
                TextButton(onClick = onDismiss) {
                    Text(
                        text = "閉じる",
                        fontSize = 14.sp,
                        color = KosodateColors.TextSecondary,
                    )
                }
            }

            Spacer(modifier = Modifier.height(16.dp))
        }
    }
}

@Composable
private fun DetailRow(
    icon: ImageVector,
    label: String,
    value: String,
) {
    // 1行目の lineHeight (18.sp) を Trim.None + Alignment.Center で固定し、
    // アイコンも同じ高さの Box 内で中央揃えにすることで、Android / iOS 問わず1行目テキストと縦位置を一致させる
    val rowLineHeight = 18.sp
    val firstLineHeightDp = with(LocalDensity.current) { rowLineHeight.toDp() }
    val rowTextStyle = LocalTextStyle.current.copy(
        fontSize = 13.sp,
        lineHeight = rowLineHeight,
        lineHeightStyle = LineHeightStyle(
            alignment = LineHeightStyle.Alignment.Center,
            trim = LineHeightStyle.Trim.None,
        ),
    )

    Row(
        modifier = Modifier.fillMaxWidth(),
        verticalAlignment = Alignment.Top,
    ) {
        Box(
            modifier = Modifier.height(firstLineHeightDp),
            contentAlignment = Alignment.Center,
        ) {
            Icon(
                imageVector = icon,
                contentDescription = null,
                tint = KosodateColors.TextSecondary,
                modifier = Modifier.size(16.dp),
            )
        }
        Spacer(modifier = Modifier.width(6.dp))
        Text(
            text = "$label：",
            style = rowTextStyle,
            fontWeight = FontWeight.SemiBold,
            color = KosodateColors.TextSecondary,
        )
        Text(
            text = value,
            style = rowTextStyle,
            color = KosodateColors.TextPrimary,
            fontWeight = FontWeight.Medium,
            modifier = Modifier.weight(1f),
        )
    }
}

private fun detectSubSourceBaseLabel(url: String): String {
    val lower = url.lowercase()
    return when {
        "instagram.com/p/" in lower || "instagram.com/reel/" in lower -> "Instagram 投稿ページ"
        "instagram.com" in lower -> "Instagram アカウント"
        "facebook.com" in lower -> "Facebook ページ"
        "gunma-igoo" in lower || "igoo" in lower -> "igoo（イグー）イベントページ"
        "mae-shakyo" in lower || "maebashi-shakyo" in lower -> "前橋市社会福祉協議会ページ"
        "city.maebashi" in lower -> "前橋市公式ページ"
        else -> "関連情報ページ"
    }
}
