package jp.maebashi.kosodate.data

import android.content.Context
import jp.maebashi.kosodate.domain.model.EventDataSourceMode
import java.io.File

/**
 * Android 向けイベントローカルキャッシュ実装（アプリ専用 `filesDir` 配下へアトミックに全件保存）
 */
class AndroidEventCacheStorage(
    context: Context,
) : EventCacheStorage {

    private val appFilesDir: File = context.applicationContext.filesDir

    override fun load(mode: EventDataSourceMode): CachedEventsSnapshot? {
        val fileName = EventCacheCodec.fileNameFor(mode) ?: return null
        val target = File(appFilesDir, fileName)
        if (!target.exists() || !target.isFile) return null
        val raw = runCatching { target.readText(Charsets.UTF_8) }.getOrNull() ?: return null
        return EventCacheCodec.decode(raw)
    }

    override fun save(mode: EventDataSourceMode, snapshot: CachedEventsSnapshot) {
        val fileName = EventCacheCodec.fileNameFor(mode) ?: return
        runCatching {
            if (!appFilesDir.exists()) {
                appFilesDir.mkdirs()
            }
            val encoded = EventCacheCodec.encode(snapshot)
            val tmpFile = File(appFilesDir, "$fileName.tmp")
            val targetFile = File(appFilesDir, fileName)
            tmpFile.writeText(encoded, Charsets.UTF_8)
            if (!tmpFile.renameTo(targetFile)) {
                targetFile.writeText(encoded, Charsets.UTF_8)
                tmpFile.delete()
            }
        }
    }
}
