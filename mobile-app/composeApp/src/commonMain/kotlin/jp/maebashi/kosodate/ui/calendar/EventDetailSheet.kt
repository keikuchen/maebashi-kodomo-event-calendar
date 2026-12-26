package jp.maebashi.kosodate.ui.calendar

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.InlineTextContent
import androidx.compose.foundation.text.appendInlineContent
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.OpenInNew
import androidx.compose.material.icons.outlined.CalendarToday
import androidx.compose.material.icons.outlined.ChildCare
import androidx.compose.material.icons.outlined.EditCalendar
import androidx.compose.material.icons.outlined.LocationOn
import androidx.compose.material.icons.outlined.Search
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
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.Placeholder
import androidx.compose.ui.text.PlaceholderVerticalAlign
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.LineHeightStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import jp.maebashi.kosodate.domain.model.CalendarEventItem
import jp.maebashi.kosodate.domain.model.ChildEvent
import jp.maebashi.kosodate.domain.model.ParticipationStatus
import jp.maebashi.kosodate.platform.PlatformLightSystemBarsForModal
import jp.maebashi.kosodate.platform.rememberAddToCalendarAction
import jp.maebashi.kosodate.platform.rememberRequestNotificationPermissionAction
import jp.maebashi.kosodate.ui.theme.KosodateColors
import jp.maebashi.kosodate.ui.theme.visualStyle
import kotlinx.datetime.isoDayNumber

/**
 * イベントタップ時に表示する詳細ボトムシート
 * - 前半（イベント情報）: 日時、会場・住所、対象年齢表記＋対象子どもバッジ、予約要否、5つの単一単語タグ、概要、外部リンク一覧、ウェブ検索リンク
 * - 後半（ユーザアクション）: 「行く」「興味あり」「行かない」の3ボタンセレクター、OS標準カレンダーへ追加
 */
@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun EventDetailSheet(
    item: CalendarEventItem,
    onDismiss: () -> Unit,
    onToggleStatus: (String, ParticipationStatus) -> Unit,
    onOpenUrl: (String) -> Unit,
    onOpenMap: (String) -> Unit = {},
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
                    val venueMapQuery = buildVenueMapQuery(event)
                    DetailRow(
                        icon = Icons.Outlined.LocationOn,
                        label = "会場",
                        value = buildString {
                            append(event.venueName)
                            if (!event.address.isNullOrBlank()) {
                                append("（${event.address}）")
                            }
                        },
                        onClick = venueMapQuery?.let { query -> { onOpenMap(query) } },
                        onClickLabel = if (venueMapQuery != null) "地図アプリで開く" else null,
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

            // 外部リンク一覧（出典・関連リンク＋ウェブ検索を同じトーンのボタンでフラット表示）
            // Material3 の OutlinedButton は最小タップ領域(48dp)により上下各約4dpの余白を持つため、
            // spacedBy(0.dp) とすることでボタン枠同士の視覚間隔を約8dpに揃える
            val externalLinks = buildEventExternalLinks(
                primarySourceUrl = event.primarySourceUrl,
                subSourceUrls = event.subSourceUrls,
            )
            Spacer(modifier = Modifier.height(10.dp))
            val linkButtonTextStyle = LocalTextStyle.current.copy(
                fontSize = 13.sp,
                lineHeight = 17.sp,
                fontWeight = FontWeight.SemiBold,
                lineHeightStyle = LineHeightStyle(
                    alignment = LineHeightStyle.Alignment.Center,
                    trim = LineHeightStyle.Trim.Both,
                ),
            )
            Column(
                modifier = Modifier.fillMaxWidth(),
                verticalArrangement = Arrangement.spacedBy(0.dp),
            ) {
                externalLinks.forEach { link ->
                    OutlinedButton(
                        onClick = { onOpenUrl(link.url) },
                        modifier = Modifier.fillMaxWidth(),
                        shape = RoundedCornerShape(10.dp),
                        border = BorderStroke(1.dp, KosodateColors.Divider),
                        colors = ButtonDefaults.outlinedButtonColors(
                            contentColor = KosodateColors.Primary,
                        ),
                        contentPadding = PaddingValues(vertical = 10.dp, horizontal = 12.dp),
                    ) {
                        Icon(
                            imageVector = Icons.AutoMirrored.Rounded.OpenInNew,
                            contentDescription = null,
                            tint = KosodateColors.Primary,
                            modifier = Modifier.size(16.dp),
                        )
                        Spacer(modifier = Modifier.width(6.dp))
                        Text(
                            text = "${link.label}を開く",
                            style = linkButtonTextStyle,
                            color = KosodateColors.Primary,
                        )
                    }
                }
                OutlinedButton(
                    onClick = { onOpenUrl(buildEventWebSearchUrl(event)) },
                    modifier = Modifier.fillMaxWidth(),
                    shape = RoundedCornerShape(10.dp),
                    border = BorderStroke(1.dp, KosodateColors.Divider),
                    colors = ButtonDefaults.outlinedButtonColors(
                        contentColor = KosodateColors.Primary,
                    ),
                    contentPadding = PaddingValues(vertical = 10.dp, horizontal = 12.dp),
                ) {
                    Icon(
                        imageVector = Icons.Outlined.Search,
                        contentDescription = null,
                        tint = KosodateColors.Primary,
                        // Search アイコンは円形レンズが上寄りのため、ひらがな先頭のラベルと視覚中心を揃える
                        modifier = Modifier
                            .size(16.dp)
                            .offset(y = 1.dp),
                    )
                    Spacer(modifier = Modifier.width(6.dp))
                    Text(
                        text = "このイベントをウェブで検索",
                        style = linkButtonTextStyle,
                        color = KosodateColors.Primary,
                    )
                }
            }

            Spacer(modifier = Modifier.height(10.dp))
            HorizontalDivider(color = KosodateColors.Divider)
            Spacer(modifier = Modifier.height(14.dp))

            // ユーザアクション: 参加ステータス（「行く」「興味あり」「行かない」）
            Text(
                text = "参加ステータス",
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
                text = "※『行く』『興味あり』にチェックしたイベントは、開催前日にプッシュ通知でお知らせします",
                fontSize = 11.sp,
                color = KosodateColors.TextSecondary,
                lineHeight = 16.sp,
            )

            Spacer(modifier = Modifier.height(14.dp))

            // ユーザアクション: OS標準カレンダー等へ予定を追加するボタン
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
    onClick: (() -> Unit)? = null,
    onClickLabel: String? = null,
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
    val isClickable = onClick != null

    Row(
        modifier = Modifier
            .fillMaxWidth()
            .then(
                if (isClickable) {
                    Modifier
                        .clip(RoundedCornerShape(6.dp))
                        .clickable(
                            role = Role.Button,
                            onClickLabel = onClickLabel,
                            onClick = onClick!!,
                        )
                } else {
                    Modifier
                },
            ),
        verticalAlignment = Alignment.Top,
    ) {
        Box(
            modifier = Modifier.height(firstLineHeightDp),
            contentAlignment = Alignment.Center,
        ) {
            Icon(
                imageVector = icon,
                contentDescription = null,
                tint = if (isClickable) KosodateColors.Primary else KosodateColors.TextSecondary,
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
        if (isClickable) {
            // iOS では全角・半角混在時に TextDecoration.Underline の高さがずれるため下線は使わず、
            // テーマカラーとテキスト末尾のインライン外部リンクアイコンでタップ可能を表現する
            val inlineIconId = "detail_row_open_icon"
            val annotatedValue = buildAnnotatedString {
                append(value)
                append(" ")
                appendInlineContent(id = inlineIconId, alternateText = "[地図]")
            }
            val inlineContent = mapOf(
                inlineIconId to InlineTextContent(
                    placeholder = Placeholder(
                        width = 14.sp,
                        height = 14.sp,
                        placeholderVerticalAlign = PlaceholderVerticalAlign.TextCenter,
                    ),
                ) {
                    Icon(
                        imageVector = Icons.AutoMirrored.Rounded.OpenInNew,
                        contentDescription = null,
                        tint = KosodateColors.Primary.copy(alpha = 0.85f),
                        modifier = Modifier.fillMaxSize(),
                    )
                },
            )
            Text(
                text = annotatedValue,
                inlineContent = inlineContent,
                style = rowTextStyle,
                color = KosodateColors.Primary,
                fontWeight = FontWeight.Medium,
                modifier = Modifier.weight(1f),
            )
        } else {
            Text(
                text = value,
                style = rowTextStyle,
                color = KosodateColors.TextPrimary,
                fontWeight = FontWeight.Medium,
                modifier = Modifier.weight(1f),
            )
        }
    }
}

internal data class EventExternalLink(
    val url: String,
    val label: String,
)

/**
 * 出典URLと関連URLを重複除外してフラットな外部リンク一覧へ整形する。
 * 社協の一覧ページ（mae-shakyo.or.jp）が出典で、主催者SNS・公式サイト等の関連URLがある場合は、
 * 最新情報を得やすい主催者側リンクを先に並べる。
 */
internal fun buildEventExternalLinks(
    primarySourceUrl: String,
    subSourceUrls: List<String>,
): List<EventExternalLink> {
    val cleanPrimary = primarySourceUrl.trim()
    val cleanSubs = subSourceUrls.map { it.trim() }.filter { it.isNotEmpty() }
    val isShakyoPrimary = "mae-shakyo" in cleanPrimary.lowercase() || "maebashi-shakyo" in cleanPrimary.lowercase()

    val rawUrls = if (isShakyoPrimary && cleanSubs.isNotEmpty()) {
        cleanSubs + listOfNotNull(cleanPrimary.takeIf { it.isNotEmpty() })
    } else {
        listOfNotNull(cleanPrimary.takeIf { it.isNotEmpty() }) + cleanSubs
    }.distinct()

    val baseLabels = rawUrls.map { detectLinkBaseLabel(it) }
    val labelCounts = baseLabels.groupingBy { it }.eachCount()
    val seenPerLabel = mutableMapOf<String, Int>()

    return rawUrls.mapIndexed { index, url ->
        val baseLabel = baseLabels[index]
        val occurrence = (seenPerLabel[baseLabel] ?: 0) + 1
        seenPerLabel[baseLabel] = occurrence
        val label = if ((labelCounts[baseLabel] ?: 0) > 1) {
            "$baseLabel（$occurrence）"
        } else {
            baseLabel
        }
        EventExternalLink(url = url, label = label)
    }
}

internal fun detectLinkBaseLabel(url: String): String {
    val lower = url.lowercase()
    return when {
        "instagram.com/p/" in lower || "instagram.com/reel/" in lower -> "Instagram投稿ページ"
        "instagram.com" in lower -> "Instagramアカウント"
        "facebook.com" in lower -> "Facebookページ"
        "kosodate-hiroba" in lower -> "前橋市子育てひろばページ"
        "gunma-igoo" in lower || "igoo" in lower -> "igooイベントページ"
        "mae-shakyo" in lower || "maebashi-shakyo" in lower -> "前橋市社会福祉協議会ページ"
        "city.maebashi" in lower -> "前橋市公式ページ"
        else -> "関連情報ページ"
    }
}

/**
 * 会場・住所から地図アプリ検索用クエリを組み立てる。
 * 「オンライン」「未定」「前橋市内」など地図で場所を特定できない抽象会場の場合は null を返す。
 */
internal fun buildVenueMapQuery(event: ChildEvent): String? {
    val cleanVenue = event.venueName.trim()
    val cleanAddress = event.address?.trim().orEmpty()
    val nonMappableVenues = setOf("オンライン", "未定", "前橋市内", "市内各所", "各家庭", "自宅")

    if (cleanAddress.isBlank()) {
        if (cleanVenue.isBlank()) return null
        val lowerVenue = cleanVenue.lowercase()
        if (cleanVenue in nonMappableVenues ||
            "オンライン" in cleanVenue ||
            "zoom" in lowerVenue ||
            "youtube" in lowerVenue
        ) {
            return null
        }
        return if ("前橋" in cleanVenue || "まえばし" in cleanVenue || "群馬" in cleanVenue) {
            cleanVenue
        } else {
            "群馬県前橋市 $cleanVenue"
        }
    }

    // 住所末尾の括弧補足（「（総合福祉会館内）」等）を除いた番地部分と会場名を組み合わせて検索精度を高める
    val baseAddress = cleanAddress
        .replace(Regex("（[^）]*）"), "")
        .replace(Regex("\\([^)]*\\)"), "")
        .trim()
        .ifBlank { cleanAddress }
    val qualifiedAddress = if ("前橋" in baseAddress || "群馬" in baseAddress) {
        baseAddress
    } else {
        "群馬県前橋市 $baseAddress"
    }

    return if (cleanVenue.isNotBlank() &&
        cleanVenue !in nonMappableVenues &&
        cleanVenue !in qualifiedAddress
    ) {
        "$qualifiedAddress $cleanVenue"
    } else {
        qualifiedAddress
    }
}

/**
 * イベント情報からウェブ検索用クエリを組み立てる。
 * タイトル単体だと全国の結果が混ざるため、「前橋」と会場名を重複なく補完する。
 */
internal fun buildEventWebSearchQuery(event: ChildEvent): String {
    val cleanTitle = event.title.trim()
    val cleanVenue = event.venueName.trim()
    val combined = "$cleanTitle $cleanVenue"
    val parts = mutableListOf<String>()
    if ("前橋" !in combined && "まえばし" !in combined) {
        parts.add("前橋")
    }
    if (cleanTitle.isNotEmpty()) {
        parts.add(cleanTitle)
    }
    val genericVenues = setOf("前橋市内", "市内各所", "オンライン", "未定")
    if (cleanVenue.isNotEmpty() && cleanVenue !in genericVenues && cleanVenue !in cleanTitle) {
        parts.add(cleanVenue)
    }
    return parts.joinToString(" ")
}

internal fun buildEventWebSearchUrl(event: ChildEvent): String {
    val query = buildEventWebSearchQuery(event)
    return "https://www.google.com/search?q=${percentEncodeQueryParam(query)}"
}

private fun percentEncodeQueryParam(value: String): String {
    val hex = "0123456789ABCDEF"
    val bytes = value.encodeToByteArray()
    val sb = StringBuilder(bytes.size * 2)
    for (b in bytes) {
        val code = b.toInt() and 0xFF
        val ch = code.toChar()
        when {
            (ch in 'A'..'Z') || (ch in 'a'..'z') || (ch in '0'..'9') || ch == '-' || ch == '_' || ch == '.' || ch == '~' -> {
                sb.append(ch)
            }
            ch == ' ' -> sb.append('+')
            else -> {
                sb.append('%')
                sb.append(hex[(code ushr 4) and 0x0F])
                sb.append(hex[code and 0x0F])
            }
        }
    }
    return sb.toString()
}
