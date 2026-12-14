package jp.maebashi.kosodate.domain.usecase

import jp.maebashi.kosodate.domain.model.ChildEvent
import jp.maebashi.kosodate.domain.model.ChildProfile
import kotlinx.datetime.LocalDate

/**
 * 子どもの生年月日とイベント開催日に基づく月齢計算・対象年齢フィルタリングエンジン
 */
object AgeFilterEngine {

    /**
     * イベント開催日 ([targetDate]) 時点での正確な月齢を計算する。
     * - 年差 × 12 + 月差、かつ `targetDate.dayOfMonth < birthDate.dayOfMonth` の場合は -1
     * - 生まれる前の日付 (`targetDate < birthDate`) の場合は負数を返す
     */
    fun calculateAgeMonthsAtDate(birthDate: LocalDate, targetDate: LocalDate): Int {
        if (targetDate < birthDate) {
            val rawDiff = (targetDate.year - birthDate.year) * 12 +
                (targetDate.monthNumber - birthDate.monthNumber) -
                if (targetDate.dayOfMonth < birthDate.dayOfMonth) 1 else 0
            return if (rawDiff < 0) rawDiff else -1
        }
        var months = (targetDate.year - birthDate.year) * 12 +
            (targetDate.monthNumber - birthDate.monthNumber)
        if (targetDate.dayOfMonth < birthDate.dayOfMonth) {
            months -= 1
        }
        return months
    }

    /**
     * イベントが登録済みの子どもたちにとって表示対象かどうか、および対象となる子どものラベル一覧を判定する。
     *
     * @return Pair<表示対象か(Boolean), マッチした子どものラベルリスト(List<String>)>
     */
    fun evaluateEventForChildren(
        event: ChildEvent,
        children: List<ChildProfile>,
        includeAmbiguousAge: Boolean,
    ): Pair<Boolean, List<String>> {
        // 1. 対象年齢が不明確なイベントの場合
        if (event.isAgeAmbiguous) {
            return if (includeAmbiguousAge) {
                true to emptyList()
            } else {
                false to emptyList()
            }
        }

        // 2. 子どもが未登録の場合（年齢不明確かつOFFの場合のみ上で除外され、それ以外は全件表示）
        if (children.isEmpty()) {
            return true to emptyList()
        }

        // 3. 子どもが1人以上登録されている場合：イベント開催日時点での各子どもの月齢で判定
        val minAge = event.minAgeMonths ?: 0
        val maxAge = event.maxAgeMonths ?: Int.MAX_VALUE

        val sortedChildren = children.sortedWith(
            compareBy<ChildProfile> { it.sortOrder }.thenBy { it.id }
        )

        val matchedLabels = sortedChildren.mapNotNull { child ->
            val ageMonths = calculateAgeMonthsAtDate(
                birthDate = child.birthDate,
                targetDate = event.eventDate,
            )
            if (ageMonths >= 0 && ageMonths in minAge..maxAge) {
                child.label
            } else {
                null
            }
        }

        return if (matchedLabels.isNotEmpty()) {
            true to matchedLabels
        } else {
            false to emptyList()
        }
    }

    /**
     * 月齢から「X歳Yヶ月」形式の表示文字列を生成する補助関数
     */
    fun formatAgeLabel(ageMonths: Int): String {
        if (ageMonths < 0) return "誕生前"
        val years = ageMonths / 12
        val months = ageMonths % 12
        return if (years == 0) {
            "${months}ヶ月"
        } else if (months == 0) {
            "${years}歳ちょうど"
        } else {
            "${years}歳${months}ヶ月"
        }
    }
}

/**
 * トップレベル関数エイリアス（直接インポート用）
 */
fun calculateAgeMonthsAtDate(birthDate: LocalDate, targetDate: LocalDate): Int =
    AgeFilterEngine.calculateAgeMonthsAtDate(birthDate, targetDate)

/**
 * トップレベル関数エイリアス（直接インポート用）
 */
fun evaluateEventForChildren(
    event: ChildEvent,
    children: List<ChildProfile>,
    includeAmbiguousAge: Boolean,
): Pair<Boolean, List<String>> =
    AgeFilterEngine.evaluateEventForChildren(event, children, includeAmbiguousAge)
