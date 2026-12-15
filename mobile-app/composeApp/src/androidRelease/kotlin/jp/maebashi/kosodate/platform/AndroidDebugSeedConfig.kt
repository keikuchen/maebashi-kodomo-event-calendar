package jp.maebashi.kosodate.platform

import jp.maebashi.kosodate.data.EventRemoteDataSource
import jp.maebashi.kosodate.domain.model.ChildEvent
import kotlinx.datetime.LocalDate

/**
 * Android Release ビルド専用：本番バイナリに検証データ・シードデータ経路を一切含めない
 */
internal fun provideAndroidDevRemoteDataSource(): EventRemoteDataSource? = null

internal fun provideAndroidDebugSeedProvider(): ((LocalDate) -> List<ChildEvent>)? = null
