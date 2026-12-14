package jp.maebashi.kosodate.ui.theme

import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.DirectionsRun
import androidx.compose.material.icons.rounded.Brush
import androidx.compose.material.icons.rounded.Cancel
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.Favorite
import androidx.compose.material.icons.rounded.Forum
import androidx.compose.material.icons.rounded.MusicNote
import androidx.compose.material.icons.rounded.Visibility
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.style.LineHeightStyle
import jp.maebashi.kosodate.domain.model.EventTag
import jp.maebashi.kosodate.domain.model.ParticipationStatus

/**
 * 前橋市子育てイベントカレンダーアプリのカラーパレット
 * 子育て世代に親しみやすく、屋外や片手操作でも視認性の高い暖かみのある配色
 */
object KosodateColors {
    val Primary = Color(0xFF2E7D5B)         // 前橋の緑・安心感
    val OnPrimary = Color(0xFFFFFFFF)
    val PrimaryContainer = Color(0xFFD8F3E5)
    val OnPrimaryContainer = Color(0xFF0B3B24)

    val Secondary = Color(0xFFE67E22)       // 温かみのあるオレンジ
    val OnSecondary = Color(0xFFFFFFFF)
    val SecondaryContainer = Color(0xFFFFE8D1)
    val OnSecondaryContainer = Color(0xFF4A2300)

    val Background = Color(0xFFFAF9F6)      // やさしいアイボリー背景
    val Surface = Color(0xFFFFFFFF)
    val SurfaceVariant = Color(0xFFF2EFE9)
    val TextPrimary = Color(0xFF2C3E50)
    val TextSecondary = Color(0xFF606F7B)
    val Divider = Color(0xFFE2DFD7)

    // 曜日カラー
    val SundayRed = Color(0xFFD9534F)
    val SaturdayBlue = Color(0xFF337AB7)

    // 参加ステータス別カラー
    val StatusGoingDot = Color(0xFF2ECC71)       // 行く（緑ドット）
    val StatusGoingBg = Color(0xFFE8F8F0)
    val StatusGoingText = Color(0xFF1E8449)

    val StatusInterestedDot = Color(0xFFF39C12)  // 興味あり（オレンジドット）
    val StatusInterestedBg = Color(0xFFFEF5E7)
    val StatusInterestedText = Color(0xFFB9770E)

    val StatusNotGoingBg = Color(0xFFF2F4F4)     // 行かない（グレー）
    val StatusNotGoingText = Color(0xFF7F8C8D)

    // 子どもラベル・年齢バッジカラー
    val ChildBadgeBg = Color(0xFFE8F4FD)
    val ChildBadgeText = Color(0xFF1B6CA8)
    val AmbiguousAgeBadgeBg = Color(0xFFF4ECF7)
    val AmbiguousAgeBadgeText = Color(0xFF6C3483)
}

/**
 * 5つの単一単語タグごとのUIスタイル定義（アクセントカラー・背景色・Material Icon）
 */
data class TagVisualStyle(
    val accentColor: Color,
    val containerColor: Color,
    val icon: ImageVector,
)

fun EventTag.visualStyle(): TagVisualStyle = when (this) {
    EventTag.MOVE -> TagVisualStyle(
        accentColor = Color(0xFFE65100),
        containerColor = Color(0xFFFFF3E0),
        icon = Icons.AutoMirrored.Rounded.DirectionsRun,
    )
    EventTag.MAKE -> TagVisualStyle(
        accentColor = Color(0xFFAD1457),
        containerColor = Color(0xFFFCE4EC),
        icon = Icons.Rounded.Brush,
    )
    EventTag.LISTEN -> TagVisualStyle(
        accentColor = Color(0xFF1565C0),
        containerColor = Color(0xFFE3F2FD),
        icon = Icons.Rounded.MusicNote,
    )
    EventTag.WATCH -> TagVisualStyle(
        accentColor = Color(0xFF6A1B9A),
        containerColor = Color(0xFFF3E5F5),
        icon = Icons.Rounded.Visibility,
    )
    EventTag.TALK -> TagVisualStyle(
        accentColor = Color(0xFF2E7D32),
        containerColor = Color(0xFFE8F5E9),
        icon = Icons.Rounded.Forum,
    )
}

/**
 * 参加ステータスごとのUIバッジスタイル定義
 */
data class StatusVisualStyle(
    val label: String,
    val icon: ImageVector?,
    val textColor: Color,
    val backgroundColor: Color,
    val dotColor: Color?,
)

fun ParticipationStatus.visualStyle(): StatusVisualStyle = when (this) {
    ParticipationStatus.GOING -> StatusVisualStyle(
        label = "行く",
        icon = Icons.Rounded.CheckCircle,
        textColor = KosodateColors.StatusGoingText,
        backgroundColor = KosodateColors.StatusGoingBg,
        dotColor = KosodateColors.StatusGoingDot,
    )
    ParticipationStatus.INTERESTED -> StatusVisualStyle(
        label = "興味あり",
        icon = Icons.Rounded.Favorite,
        textColor = KosodateColors.StatusInterestedText,
        backgroundColor = KosodateColors.StatusInterestedBg,
        dotColor = KosodateColors.StatusInterestedDot,
    )
    ParticipationStatus.NOT_GOING -> StatusVisualStyle(
        label = "行かない",
        icon = Icons.Rounded.Cancel,
        textColor = KosodateColors.StatusNotGoingText,
        backgroundColor = KosodateColors.StatusNotGoingBg,
        dotColor = null,
    )
    ParticipationStatus.UNSET -> StatusVisualStyle(
        label = "未設定",
        icon = null,
        textColor = KosodateColors.TextSecondary,
        backgroundColor = KosodateColors.SurfaceVariant,
        dotColor = null,
    )
}

private val LightColorScheme = lightColorScheme(
    primary = KosodateColors.Primary,
    onPrimary = KosodateColors.OnPrimary,
    primaryContainer = KosodateColors.PrimaryContainer,
    onPrimaryContainer = KosodateColors.OnPrimaryContainer,
    secondary = KosodateColors.Secondary,
    onSecondary = KosodateColors.OnSecondary,
    secondaryContainer = KosodateColors.SecondaryContainer,
    onSecondaryContainer = KosodateColors.OnSecondaryContainer,
    background = KosodateColors.Background,
    surface = KosodateColors.Surface,
    surfaceVariant = KosodateColors.SurfaceVariant,
    onBackground = KosodateColors.TextPrimary,
    onSurface = KosodateColors.TextPrimary,
    onSurfaceVariant = KosodateColors.TextSecondary,
)

private val CenteredLineHeightStyle = LineHeightStyle(
    alignment = LineHeightStyle.Alignment.Center,
    trim = LineHeightStyle.Trim.Both,
)

private val DefaultTypography = Typography()

private val KosodateTypography = Typography(
    displayLarge = DefaultTypography.displayLarge.copy(lineHeightStyle = CenteredLineHeightStyle),
    displayMedium = DefaultTypography.displayMedium.copy(lineHeightStyle = CenteredLineHeightStyle),
    displaySmall = DefaultTypography.displaySmall.copy(lineHeightStyle = CenteredLineHeightStyle),
    headlineLarge = DefaultTypography.headlineLarge.copy(lineHeightStyle = CenteredLineHeightStyle),
    headlineMedium = DefaultTypography.headlineMedium.copy(lineHeightStyle = CenteredLineHeightStyle),
    headlineSmall = DefaultTypography.headlineSmall.copy(lineHeightStyle = CenteredLineHeightStyle),
    titleLarge = DefaultTypography.titleLarge.copy(lineHeightStyle = CenteredLineHeightStyle),
    titleMedium = DefaultTypography.titleMedium.copy(lineHeightStyle = CenteredLineHeightStyle),
    titleSmall = DefaultTypography.titleSmall.copy(lineHeightStyle = CenteredLineHeightStyle),
    bodyLarge = DefaultTypography.bodyLarge.copy(lineHeightStyle = CenteredLineHeightStyle),
    bodyMedium = DefaultTypography.bodyMedium.copy(lineHeightStyle = CenteredLineHeightStyle),
    bodySmall = DefaultTypography.bodySmall.copy(lineHeightStyle = CenteredLineHeightStyle),
    labelLarge = DefaultTypography.labelLarge.copy(lineHeightStyle = CenteredLineHeightStyle),
    labelMedium = DefaultTypography.labelMedium.copy(lineHeightStyle = CenteredLineHeightStyle),
    labelSmall = DefaultTypography.labelSmall.copy(lineHeightStyle = CenteredLineHeightStyle),
)

@Composable
fun KosodateTheme(
    content: @Composable () -> Unit,
) {
    MaterialTheme(
        colorScheme = LightColorScheme,
        typography = KosodateTypography,
        content = content,
    )
}
