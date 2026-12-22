package jp.maebashi.kosodate.data

import jp.maebashi.kosodate.domain.model.ChildProfile
import jp.maebashi.kosodate.domain.model.ParticipationStatus
import jp.maebashi.kosodate.domain.model.UserSettings
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

/**
 * ローカルストレージへ永続化するユーザー状態スナップショット
 * - 子どもプロフィール一覧（ラベル名・生年月日・並び順）
 * - アプリ設定（対象年齢不明確イベント表示・前日通知ON/OFF・通知時刻）
 * - イベント参加ステータス（`UNSET` 以外の「行く」「興味あり」「行かない」）
 */
@Serializable
data class PersistedUserState(
    val schemaVersion: Int = 1,
    val children: List<ChildProfile> = emptyList(),
    val settings: UserSettings = UserSettings(),
    val statuses: Map<String, ParticipationStatus> = emptyMap(),
)

/**
 * プラットフォーム固有のローカルストレージへユーザー状態を保存・読込する抽象インターフェース
 */
interface UserStateStorage {
    fun load(): PersistedUserState?
    fun save(state: PersistedUserState)
}

/**
 * テストやプレビュー用の No-op ストレージ実装
 */
object NoOpUserStateStorage : UserStateStorage {
    override fun load(): PersistedUserState? = null
    override fun save(state: PersistedUserState) = Unit
}

internal object UserStateCodec {
    const val FILE_NAME = "user_state.json"

    val json = Json {
        ignoreUnknownKeys = true
        isLenient = true
        coerceInputValues = true
    }

    fun encode(state: PersistedUserState): String =
        json.encodeToString(PersistedUserState.serializer(), state)

    fun decode(raw: String): PersistedUserState? = runCatching {
        json.decodeFromString(PersistedUserState.serializer(), raw)
    }.getOrNull()
}
