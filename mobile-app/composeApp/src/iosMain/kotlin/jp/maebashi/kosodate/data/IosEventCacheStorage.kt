package jp.maebashi.kosodate.data

import jp.maebashi.kosodate.domain.model.EventDataSourceMode
import kotlinx.cinterop.BetaInteropApi
import kotlinx.cinterop.ExperimentalForeignApi
import platform.Foundation.NSApplicationSupportDirectory
import platform.Foundation.NSFileManager
import platform.Foundation.NSString
import platform.Foundation.NSUTF8StringEncoding
import platform.Foundation.NSUserDomainMask
import platform.Foundation.create
import platform.Foundation.stringWithContentsOfFile
import platform.Foundation.writeToFile

/**
 * iOS 向けイベントローカルキャッシュ実装（`Application Support` 配下へアトミックに全件保存）
 */
@OptIn(ExperimentalForeignApi::class, BetaInteropApi::class)
class IosEventCacheStorage : EventCacheStorage {

    private fun resolveFilePath(mode: EventDataSourceMode): String? {
        val fileName = EventCacheCodec.fileNameFor(mode) ?: return null
        val fileManager = NSFileManager.defaultManager
        val baseUrl = fileManager.URLForDirectory(
            directory = NSApplicationSupportDirectory,
            inDomain = NSUserDomainMask,
            appropriateForURL = null,
            create = true,
            error = null,
        ) ?: return null
        val basePath = baseUrl.path ?: return null
        if (!fileManager.fileExistsAtPath(basePath)) {
            fileManager.createDirectoryAtPath(
                path = basePath,
                withIntermediateDirectories = true,
                attributes = null,
                error = null,
            )
        }
        return "$basePath/$fileName"
    }

    override fun load(mode: EventDataSourceMode): CachedEventsSnapshot? {
        val path = resolveFilePath(mode) ?: return null
        if (!NSFileManager.defaultManager.fileExistsAtPath(path)) return null
        val raw = NSString.stringWithContentsOfFile(
            path = path,
            encoding = NSUTF8StringEncoding,
            error = null,
        ) ?: return null
        return EventCacheCodec.decode(raw)
    }

    override fun save(mode: EventDataSourceMode, snapshot: CachedEventsSnapshot) {
        val path = resolveFilePath(mode) ?: return
        val encoded = EventCacheCodec.encode(snapshot)
        val nsString = NSString.create(string = encoded)
        nsString.writeToFile(
            path = path,
            atomically = true,
            encoding = NSUTF8StringEncoding,
            error = null,
        )
    }
}
