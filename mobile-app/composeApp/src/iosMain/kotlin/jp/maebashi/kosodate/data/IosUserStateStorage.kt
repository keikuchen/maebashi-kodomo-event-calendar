package jp.maebashi.kosodate.data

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
 * iOS 向けユーザー状態永続化実装（`Application Support` 配下へアトミック保存）
 */
@OptIn(ExperimentalForeignApi::class, BetaInteropApi::class)
class IosUserStateStorage : UserStateStorage {

    private fun resolveFilePath(): String? {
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
        return "$basePath/${UserStateCodec.FILE_NAME}"
    }

    override fun load(): PersistedUserState? {
        val path = resolveFilePath() ?: return null
        if (!NSFileManager.defaultManager.fileExistsAtPath(path)) return null
        val raw = NSString.stringWithContentsOfFile(
            path = path,
            encoding = NSUTF8StringEncoding,
            error = null,
        ) ?: return null
        return UserStateCodec.decode(raw)
    }

    override fun save(state: PersistedUserState) {
        val path = resolveFilePath() ?: return
        val encoded = UserStateCodec.encode(state)
        val nsString = NSString.create(string = encoded)
        nsString.writeToFile(
            path = path,
            atomically = true,
            encoding = NSUTF8StringEncoding,
            error = null,
        )
    }
}
