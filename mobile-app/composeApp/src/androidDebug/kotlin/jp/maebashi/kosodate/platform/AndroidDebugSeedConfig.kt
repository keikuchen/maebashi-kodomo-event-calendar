package jp.maebashi.kosodate.platform

import jp.maebashi.kosodate.data.MaebashiSeedDataSource
import jp.maebashi.kosodate.domain.model.ChildEvent
import kotlinx.datetime.LocalDate

/**
 * Android Debug ビルド専用：開発者メニューから1タップでテスト用シードデータへ切替可能にする
 */
internal fun provideAndroidDebugSeedProvider(): ((LocalDate) -> List<ChildEvent>)? = { today ->
    MaebashiSeedDataSource.getSeedEvents(today)
}
