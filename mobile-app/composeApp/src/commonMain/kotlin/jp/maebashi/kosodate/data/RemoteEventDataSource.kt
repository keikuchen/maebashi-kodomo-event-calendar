package jp.maebashi.kosodate.data

import io.ktor.client.HttpClient
import io.ktor.client.request.get
import io.ktor.client.statement.bodyAsText
import io.ktor.http.isSuccess
import jp.maebashi.kosodate.domain.model.ChildEvent
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

/**
 * プラットフォーム固有の Ktor HttpClient（Android: OkHttp / iOS: Darwin）を生成する
 */
expect fun createPlatformHttpClient(): HttpClient

/**
 * GitHub Actions クローラーが出力する `data/events.json` のスキーマ
 */
@Serializable
data class EventsFeedResponse(
    val schemaVersion: Int = 1,
    val generatedAt: String? = null,
    val windowStart: String? = null,
    val windowEnd: String? = null,
    val events: List<ChildEvent> = emptyList(),
)

/**
 * 実イベントデータをネットワークから取得するデータソース抽象インターフェース
 */
interface EventRemoteDataSource {
    suspend fun fetchEvents(): Result<EventsFeedResponse>
}

/**
 * GitHub 上に定期配信される `data/events.json` を Ktor で取得する本番用データソース
 */
class KtorEventRemoteDataSource(
    private val feedUrl: String = DEFAULT_EVENTS_FEED_URL,
    private val httpClient: HttpClient = createPlatformHttpClient(),
) : EventRemoteDataSource {

    private val json = Json {
        ignoreUnknownKeys = true
        isLenient = true
        coerceInputValues = true
    }

    override suspend fun fetchEvents(): Result<EventsFeedResponse> = runCatching {
        val response = httpClient.get(feedUrl)
        if (!response.status.isSuccess()) {
            error("イベント情報の取得に失敗しました (HTTP ${response.status.value})")
        }
        val rawBody = response.bodyAsText()
        json.decodeFromString(EventsFeedResponse.serializer(), rawBody)
    }

    companion object {
        const val PRODUCTION_EVENTS_FEED_URL =
            "https://raw.githubusercontent.com/keikuchen/maebashi-kodomo-event-calendar/data/events.json"
        const val DEV_EVENTS_FEED_URL =
            "https://raw.githubusercontent.com/keikuchen/maebashi-kodomo-event-calendar/data-dev/events.json"
        const val DEFAULT_EVENTS_FEED_URL = PRODUCTION_EVENTS_FEED_URL
    }
}
