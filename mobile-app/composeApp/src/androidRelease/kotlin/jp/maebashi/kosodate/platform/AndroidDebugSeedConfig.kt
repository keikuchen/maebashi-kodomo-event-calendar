package jp.maebashi.kosodate.platform

import jp.maebashi.kosodate.domain.model.ChildEvent
import kotlinx.datetime.LocalDate

/**
 * Android Release ビルド専用：本番バイナリにシードデータ経路を一切含めない
 */
internal fun provideAndroidDebugSeedProvider(): ((LocalDate) -> List<ChildEvent>)? = null
