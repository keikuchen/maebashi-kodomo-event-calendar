package jp.maebashi.kosodate.platform

import jp.maebashi.kosodate.data.EventRemoteDataSource
import jp.maebashi.kosodate.data.KtorEventRemoteDataSource
import jp.maebashi.kosodate.data.MaebashiSeedDataSource
import jp.maebashi.kosodate.domain.model.ChildEvent
import kotlinx.datetime.LocalDate

/**
 * Android Debug ビルド専用：開発者メニューから data-dev / テスト用シードデータへ切替可能にする
 */
internal fun provideAndroidDevRemoteDataSource(): EventRemoteDataSource? =
    KtorEventRemoteDataSource(feedUrl = KtorEventRemoteDataSource.DEV_EVENTS_FEED_URL)

internal fun provideAndroidDebugSeedProvider(): ((LocalDate) -> List<ChildEvent>)? = { today ->
    MaebashiSeedDataSource.getSeedEvents(today)
}
