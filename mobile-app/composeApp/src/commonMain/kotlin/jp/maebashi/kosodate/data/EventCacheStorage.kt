package jp.maebashi.kosodate.data

import jp.maebashi.kosodate.domain.model.EventDataSourceMode
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

/**
 * ローカルストレージへ永続化するイベントデータセットのスナップショット
 * - [feed]: クローラー配信の `EventsFeedResponse`（イベント一覧＋`generatedAt`）
 * - [savedAtEpochMillis]: 端末が保存した時刻（`generatedAt` 欠損時のフォールバック表示用）
 */
@Serializable
data class CachedEventsSnapshot(
    val feed: EventsFeedResponse,
    val savedAtEpochMillis: Long,
)

/**
 * プラットフォーム固有のローカルストレージへイベントデータセットを保存・読込する抽象インターフェース。
 * - `PRODUCTION`（`data`）と `DEV_BRANCH`（`data-dev`）で保存先を分離し、相互汚染を防ぐ
 * - `SEED` は保存対象外（キャッシュしない）
 */
interface EventCacheStorage {
    fun load(mode: EventDataSourceMode): CachedEventsSnapshot?
    fun save(mode: EventDataSourceMode, snapshot: CachedEventsSnapshot)
}

/**
 * テストやプレビュー用の No-op キャッシュ実装
 */
object NoOpEventCacheStorage : EventCacheStorage {
    override fun load(mode: EventDataSourceMode): CachedEventsSnapshot? = null
    override fun save(mode: EventDataSourceMode, snapshot: CachedEventsSnapshot) = Unit
}

internal object EventCacheCodec {
    val json = Json {
        ignoreUnknownKeys = true
        isLenient = true
        coerceInputValues = true
    }

    fun fileNameFor(mode: EventDataSourceMode): String? = when (mode) {
        EventDataSourceMode.PRODUCTION -> "events_cache_production.json"
        EventDataSourceMode.DEV_BRANCH -> "events_cache_dev.json"
        EventDataSourceMode.SEED -> null
    }

    fun encode(snapshot: CachedEventsSnapshot): String =
        json.encodeToString(CachedEventsSnapshot.serializer(), snapshot)

    fun decode(raw: String): CachedEventsSnapshot? = runCatching {
        json.decodeFromString(CachedEventsSnapshot.serializer(), raw)
    }.getOrNull()
}
