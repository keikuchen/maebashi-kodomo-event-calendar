package jp.maebashi.kosodate.data

import android.content.Context
import java.io.File

/**
 * Android 向けユーザー状態永続化実装（アプリ専用 `filesDir` 配下へアトミック保存）
 */
class AndroidUserStateStorage(
    context: Context,
) : UserStateStorage {

    private val appFilesDir: File = context.applicationContext.filesDir

    override fun load(): PersistedUserState? {
        val target = File(appFilesDir, UserStateCodec.FILE_NAME)
        if (!target.exists() || !target.isFile) return null
        val raw = runCatching { target.readText(Charsets.UTF_8) }.getOrNull() ?: return null
        return UserStateCodec.decode(raw)
    }

    override fun save(state: PersistedUserState) {
        runCatching {
            if (!appFilesDir.exists()) {
                appFilesDir.mkdirs()
            }
            val encoded = UserStateCodec.encode(state)
            val tmpFile = File(appFilesDir, "${UserStateCodec.FILE_NAME}.tmp")
            val targetFile = File(appFilesDir, UserStateCodec.FILE_NAME)
            tmpFile.writeText(encoded, Charsets.UTF_8)
            if (!tmpFile.renameTo(targetFile)) {
                targetFile.writeText(encoded, Charsets.UTF_8)
                tmpFile.delete()
            }
        }
    }
}
