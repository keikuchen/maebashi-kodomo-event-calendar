package jp.maebashi.kosodate.data

import jp.maebashi.kosodate.domain.model.ChildEvent
import jp.maebashi.kosodate.domain.model.ChildProfile
import jp.maebashi.kosodate.domain.model.EventTag
import kotlinx.datetime.Clock
import kotlinx.datetime.DatePeriod
import kotlinx.datetime.LocalDate
import kotlinx.datetime.LocalTime
import kotlinx.datetime.TimeZone
import kotlinx.datetime.minus
import kotlinx.datetime.plus
import kotlinx.datetime.todayIn

/**
 * Phase 2 クローラー・名寄せパイプラインが出力した
 * 前橋市4大情報源（前橋市公式HP、前橋市社会福祉協議会、igoo、Instagram）の正規化済みイベントシードデータ
 */
object MaebashiSeedDataSource {

    /**
     * アプリ全体の共通基準日（システム現在日）
     * [KosodateViewModel] の初期表示年月・選択日と [MaebashiSeedDataSource] のイベント開催年月を完全に一致させる。
     */
    val DEFAULT_REFERENCE_DATE: LocalDate
        get() = Clock.System.todayIn(TimeZone.currentSystemDefault())

    /**
     * 初期サンプル用の子どもプロフィール（第一子: 約3歳2ヶ月、第二子: 約0歳8ヶ月）
     */
    fun getDefaultChildren(
        referenceDate: LocalDate = DEFAULT_REFERENCE_DATE,
    ): List<ChildProfile> {
        return listOf(
            ChildProfile(
                id = "child_default_1",
                label = "第一子",
                birthDate = referenceDate.minus(DatePeriod(years = 3, months = 2)),
                sortOrder = 0,
            ),
            ChildProfile(
                id = "child_default_2",
                label = "第二子",
                birthDate = referenceDate.minus(DatePeriod(months = 8)),
                sortOrder = 1,
            ),
        )
    }

    /**
     * 基準日（デフォルトは [DEFAULT_REFERENCE_DATE]）の月を中心に、4大情報源の名寄せ済みイベント17件を返す。
     * - 5つの単一単語タグ（動く / 作る / 聴く / 見る / 話す）を網羅
     * - 乳児向け（0〜11ヶ月）、幼児向け（1〜3歳、3〜5歳）、未就学児全般、対象年齢不明確（isAgeAmbiguous=true）を含む
     * - 複数情報源（市HP＋igoo＋Instagram等）が名寄せ統合されたイベント（subSourceUrls付き）を含む
     * - 当日・明日（前日通知テスト対象）および全項目上限文字数（約2,430文字）のUI確認用イベントを含む
     */
    fun getSeedEvents(
        referenceDate: LocalDate = DEFAULT_REFERENCE_DATE,
    ): List<ChildEvent> {
        val year = referenceDate.year
        val month = referenceDate.monthNumber
        val tomorrow = referenceDate.plus(DatePeriod(days = 1))
        val dayAfterTomorrow = referenceDate.plus(DatePeriod(days = 2))

        fun dateInMonth(day: Int): LocalDate {
            val safeDay = day.coerceIn(1, 28)
            return LocalDate(year, month, safeDay)
        }

        return listOf(
            // 1. 当日開催：前橋市子育てひろば（市HP + igoo 名寄せ統合）
            ChildEvent(
                id = "evt_genki21_baby_massage",
                facilityId = "genki21_hiroba",
                dedupKey = "genki21_hiroba:${referenceDate}:ベビーマッサージとふれあい遊び",
                title = "ベビーマッサージとふれあい遊び",
                summary = "助産師さんと一緒にオイルを使わないやさしいベビーマッサージと手遊び歌を楽しみます。保護者同士のおしゃべりタイムもあります。",
                eventDate = referenceDate,
                startTime = LocalTime(10, 30),
                endTime = LocalTime(11, 30),
                venueName = "前橋市子育てひろば（元気21・3階）",
                address = "前橋市本町二丁目12番1号 前橋プラザ元気21 3階",
                minAgeMonths = 2,
                maxAgeMonths = 11,
                isAgeAmbiguous = false,
                targetAgeRawText = "生後2ヶ月〜11ヶ月の赤ちゃんと保護者",
                requiresReservation = true,
                tags = listOf(EventTag.MOVE, EventTag.TALK),
                primarySourceUrl = "https://www.city.maebashi.gunma.jp/kosodate/event/genki21_baby.html",
                subSourceUrls = listOf(
                    "https://igoo.info/events/genki21-baby-massage",
                    "https://kosodate-hiroba.jp/events/baby-massage",
                ),
            ),

            // 2. 当日開催：前橋市児童文化センター（市HP + Instagram 名寄せ統合）
            ChildEvent(
                id = "evt_jidoubunka_planetarium",
                facilityId = "jidoubunka",
                dedupKey = "jidoubunka:${referenceDate}:こどものじかんプラネタリウム星空さんぽ",
                title = "こどものじかんプラネタリウム「星空さんぽ」",
                summary = "途中で泣いてしまってもおしゃべりしても大丈夫！小さなお子さま向けに明るめのドームで季節の星座と手遊びを楽しむ特別投影です。",
                eventDate = referenceDate,
                startTime = LocalTime(14, 0),
                endTime = LocalTime(14, 40),
                venueName = "前橋市児童文化センター",
                address = "前橋市西片貝町五丁目8番地",
                minAgeMonths = 0,
                maxAgeMonths = 71,
                isAgeAmbiguous = false,
                targetAgeRawText = "0歳〜未就学児と保護者",
                requiresReservation = false,
                tags = listOf(EventTag.WATCH, EventTag.LISTEN),
                primarySourceUrl = "https://www.city.maebashi.gunma.jp/soshiki/kyoiku/jidobunka/suishin/1/1/4096.html",
                subSourceUrls = listOf(
                    "https://www.instagram.com/p/maebashi_jidoubunka_planet/",
                ),
            ),

            // 3. 明日開催（前日通知テスト好適）：前橋すくすくこども館（igoo + Instagram 名寄せ統合）
            ChildEvent(
                id = "evt_sukusuku_rhythm",
                facilityId = "sukusuku_kodomokan",
                dedupKey = "sukusuku_kodomokan:${tomorrow}:親子でわくわくリトミック体操",
                title = "親子でわくわくリトミック＆リズム体操",
                summary = "ピアノの生演奏に合わせてジャンプや行進！音楽を聴きながら親子で楽しく体を動かす人気プログラムです。",
                eventDate = tomorrow,
                startTime = LocalTime(10, 0),
                endTime = LocalTime(11, 0),
                venueName = "前橋すくすくこども館",
                address = "前橋市文京町二丁目20番22号",
                minAgeMonths = 12,
                maxAgeMonths = 47,
                isAgeAmbiguous = false,
                targetAgeRawText = "1歳〜3歳児と保護者",
                requiresReservation = true,
                tags = listOf(EventTag.MOVE, EventTag.LISTEN),
                primarySourceUrl = "https://igoo.info/events/sukusuku-rhythm-gym",
                subSourceUrls = listOf(
                    "https://www.instagram.com/p/maebashi_asuka_rhythm/",
                ),
            ),

            // 4. 明日開催（前日通知テスト好適）：前橋市社会福祉協議会 子育てサロン（社協 + 市HP）
            ChildEvent(
                id = "evt_shakyo_kosodate_salon",
                facilityId = "sogo_fukushi_kaikan",
                dedupKey = "sogo_fukushi_kaikan:${tomorrow}:ふれあい子育てサロンにこにこ広場",
                title = "ふれあい子育てサロン「にこにこ広場」",
                summary = "地域の民生委員・児童委員や子育てサポーターと一緒に、季節の折り紙工作や絵本の読み聞かせ、子育て情報交換を行います。",
                eventDate = tomorrow,
                startTime = LocalTime(10, 30),
                endTime = LocalTime(11, 45),
                venueName = "前橋市総合福祉会館",
                address = "前橋市日吉町二丁目17番地10",
                minAgeMonths = 0,
                maxAgeMonths = 47,
                isAgeAmbiguous = false,
                targetAgeRawText = "0歳〜3歳の乳幼児と保護者",
                requiresReservation = false,
                tags = listOf(EventTag.TALK, EventTag.MAKE),
                primarySourceUrl = "https://www.mae-shakyo.or.jp/kosodate/salon_nikoniko.html",
                subSourceUrls = listOf(
                    "https://www.city.maebashi.gunma.jp/kosodate/salon/nikoniko.html",
                ),
            ),

            // 5. 明後日開催：前橋市立第二保育所 おやこのひろば（Instagram + 市HP 名寄せ統合）
            ChildEvent(
                id = "evt_daini_sensory_craft",
                facilityId = "daini_hoikusho",
                dedupKey = "daini_hoikusho:${dayAfterTomorrow}:季節の手形足形アートと感触あそび",
                title = "季節の手形・足形アートと感触あそび",
                summary = "お子さまの成長記録になる手形・足形スタンプで季節のカードを作ります。寒天や新聞紙を使った感触あそびコーナーも同時開催。",
                eventDate = dayAfterTomorrow,
                startTime = LocalTime(9, 45),
                endTime = LocalTime(11, 15),
                venueName = "前橋市立第二保育所（おやこのひろば）",
                address = "前橋市文京町",
                minAgeMonths = 0,
                maxAgeMonths = 35,
                isAgeAmbiguous = false,
                targetAgeRawText = "0歳〜2歳児と保護者",
                requiresReservation = true,
                tags = listOf(EventTag.MAKE),
                primarySourceUrl = "https://www.instagram.com/p/daini_oyakonohiroba_craft/",
                subSourceUrls = listOf(
                    "https://www.city.maebashi.gunma.jp/kosodate/shien/daini_oyako.html",
                ),
            ),

            // 6. 日吉児童館：おはなし会とパネルシアター
            ChildEvent(
                id = "evt_hiyoshi_storytime",
                facilityId = "hiyoshi_jidoukan",
                dedupKey = "hiyoshi_jidoukan:${dateInMonth(3)}:えほんとパネルシアターのおはなし会",
                title = "えほんとパネルシアターのおはなし会",
                summary = "大型絵本やブラックパネルシアター、わらべうたをみんなで楽しみます。申込不要で気軽に参加できます。",
                eventDate = dateInMonth(3),
                startTime = LocalTime(10, 30),
                endTime = LocalTime(11, 15),
                venueName = "日吉児童館",
                address = "前橋市日吉町二丁目17番地10",
                minAgeMonths = 0,
                maxAgeMonths = 71,
                isAgeAmbiguous = false,
                targetAgeRawText = "乳幼児（0歳〜就学前）と保護者",
                requiresReservation = false,
                tags = listOf(EventTag.LISTEN, EventTag.WATCH),
                primarySourceUrl = "https://www.city.maebashi.gunma.jp/kosodate/jidokan/hiyoshi.html",
            ),

            // 7. 朝倉児童館：ダンボール工作ワークショップ
            ChildEvent(
                id = "evt_asakura_cardboard_craft",
                facilityId = "asakura_jidoukan",
                dedupKey = "asakura_jidoukan:${dateInMonth(8)}:おやこで作ろうコロコロ迷路と車工作",
                title = "おやこで作ろう！コロコロ迷路と車工作",
                summary = "身近な空き箱や紙コップ、キャップを使って転がるおもちゃや迷路を作ります。ハサミの練習にもぴったりです。",
                eventDate = dateInMonth(8),
                startTime = LocalTime(10, 0),
                endTime = LocalTime(11, 30),
                venueName = "朝倉児童館",
                address = "前橋市朝倉町四丁目12番地5",
                minAgeMonths = 24,
                maxAgeMonths = 71,
                isAgeAmbiguous = false,
                targetAgeRawText = "2歳〜未就学児と保護者",
                requiresReservation = true,
                tags = listOf(EventTag.MAKE),
                primarySourceUrl = "https://igoo.info/events/asakura-jidoukan-craft",
                subSourceUrls = listOf(
                    "https://www.city.maebashi.gunma.jp/kosodate/jidokan/asakura.html",
                ),
            ),

            // 8. 楽歩道前橋公園・るなぱあく：青空おやこ運動あそび
            ChildEvent(
                id = "evt_maebashi_park_undou",
                facilityId = "maebashi_park",
                dedupKey = "maebashi_park:${dateInMonth(11)}:前橋公園芝生ひろば青空おやこ運動あそび",
                title = "前橋公園芝生ひろば「青空おやこ運動あそび」",
                summary = "パラバルーンやしっぽ取り、しゃぼん玉追いかけっこなど、広い芝生の上で思いきり体を動かして遊びます。",
                eventDate = dateInMonth(11),
                startTime = LocalTime(10, 0),
                endTime = LocalTime(11, 30),
                venueName = "楽歩道前橋公園",
                address = "前橋市大手町三丁目16番1号",
                minAgeMonths = 12,
                maxAgeMonths = 71,
                isAgeAmbiguous = false,
                targetAgeRawText = "歩き始め（1歳頃）〜未就学児と保護者",
                requiresReservation = false,
                tags = listOf(EventTag.MOVE),
                primarySourceUrl = "https://igoo.info/events/maebashi-park-outdoor-play",
            ),

            // 9. 大友児童館：0歳児ママ・パパのほっとおしゃべりカフェ
            ChildEvent(
                id = "evt_ootomo_baby_talk",
                facilityId = "ootomo_jidoukan",
                dedupKey = "ootomo_jidoukan:${dateInMonth(13)}:0歳児ママパパのほっとおしゃべりカフェ",
                title = "0歳児ママ・パパのほっとおしゃべりカフェ",
                summary = "離乳食や夜泣き、お出かけスポットなど、同じ0歳児を育てる保護者同士で気軽におしゃべり＆身体測定ができます。",
                eventDate = dateInMonth(13),
                startTime = LocalTime(10, 30),
                endTime = LocalTime(11, 30),
                venueName = "大友児童館",
                address = "前橋市大友町二丁目16番地2",
                minAgeMonths = 0,
                maxAgeMonths = 11,
                isAgeAmbiguous = false,
                targetAgeRawText = "0歳（0ヶ月〜11ヶ月）の赤ちゃんと保護者",
                requiresReservation = false,
                tags = listOf(EventTag.TALK),
                primarySourceUrl = "https://www.city.maebashi.gunma.jp/kosodate/jidokan/ootomo.html",
            ),

            // 10. 前橋中央イベント広場：まえばし親子マルシェ＆人形劇ステージ（対象年齢不明確イベント1）
            ChildEvent(
                id = "evt_chuo_marche_ambiguous",
                facilityId = "chuo_event_hiroba",
                dedupKey = "chuo_event_hiroba:${dateInMonth(15)}:まえばし親子マルシェと街角人形劇ステージ",
                title = "まえばし親子マルシェ＆街角人形劇ステージ",
                summary = "地元劇団による人形劇ステージやハンドメイド雑貨・キッチンカーが集まる屋外マルシェ。どなたでも観覧無料です。",
                eventDate = dateInMonth(15),
                startTime = LocalTime(11, 0),
                endTime = LocalTime(15, 0),
                venueName = "前橋中央イベント広場",
                address = "前橋市千代田町二丁目8番21号",
                minAgeMonths = null,
                maxAgeMonths = null,
                isAgeAmbiguous = true,
                targetAgeRawText = "どなたでも（子育て世帯歓迎）",
                requiresReservation = false,
                tags = listOf(EventTag.WATCH, EventTag.MAKE),
                primarySourceUrl = "https://igoo.info/events/maebashi-oyako-marche",
                subSourceUrls = listOf(
                    "https://www.city.maebashi.gunma.jp/event/chuo_marche.html",
                ),
            ),

            // 11. 下小出児童館：サーキット運動あそび
            ChildEvent(
                id = "evt_shimokoide_circuit",
                facilityId = "shimokoide_jidoukan",
                dedupKey = "shimokoide_jidoukan:${dateInMonth(18)}:わくわくトンネルと平均台サーキットあそび",
                title = "わくわくトンネル＆平均台サーキットあそび",
                summary = "マット、トンネル、ミニトランポリン、平均台を組み合わせた室内アスレチックコースで楽しく体を動かします。",
                eventDate = dateInMonth(18),
                startTime = LocalTime(10, 15),
                endTime = LocalTime(11, 30),
                venueName = "下小出児童館",
                address = "前橋市下小出町二丁目35番地4",
                minAgeMonths = 18,
                maxAgeMonths = 71,
                isAgeAmbiguous = false,
                targetAgeRawText = "1歳6ヶ月〜未就学児と保護者",
                requiresReservation = false,
                tags = listOf(EventTag.MOVE),
                primarySourceUrl = "https://www.city.maebashi.gunma.jp/kosodate/jidokan/shimokoide.html",
            ),

            // 12. 前橋市中央公民館：おやこで聴くミニ音楽会（対象年齢不明確イベント2）
            ChildEvent(
                id = "evt_chuo_kominkan_concert_ambiguous",
                facilityId = "chuo_kominkan",
                dedupKey = "chuo_kominkan:${dateInMonth(20)}:おやこで聴く木管アンサンブルミニ音楽会",
                title = "おやこで聴く木管アンサンブル・ミニ音楽会",
                summary = "フルートやクラリネットによる童謡・アニメソングのミニコンサート。ベビーカーのまま入場でき、手拍子で参加できます。",
                eventDate = dateInMonth(20),
                startTime = LocalTime(13, 30),
                endTime = LocalTime(14, 30),
                venueName = "前橋市中央公民館（元気21）",
                address = "前橋市本町二丁目12番1号",
                minAgeMonths = null,
                maxAgeMonths = null,
                isAgeAmbiguous = true,
                targetAgeRawText = "年齢制限なし（小さなお子さま連れ歓迎）",
                requiresReservation = true,
                tags = listOf(EventTag.LISTEN, EventTag.WATCH),
                primarySourceUrl = "https://www.city.maebashi.gunma.jp/soshiki/kyoiku/chuokominkan/concert.html",
                subSourceUrls = listOf(
                    "https://igoo.info/events/genki21-ensemble-concert",
                ),
            ),

            // 13. 粕川児童館：木の実と落ち葉の秋工作
            ChildEvent(
                id = "evt_kasukawa_nature_craft",
                facilityId = "kasukawa_jidoukan",
                dedupKey = "kasukawa_jidoukan:${dateInMonth(22)}:どんぐりと木の実のおもちゃ作り",
                title = "どんぐりと木の実のマラカス＆おもちゃ作り",
                summary = "どんぐりを使った音の鳴るマラカスやリースを作ります。作ったマラカスで最後におうた遊びもします。",
                eventDate = dateInMonth(22),
                startTime = LocalTime(10, 30),
                endTime = LocalTime(11, 30),
                venueName = "粕川児童館",
                address = "前橋市粕川町西田面204番地2",
                minAgeMonths = 12,
                maxAgeMonths = 71,
                isAgeAmbiguous = false,
                targetAgeRawText = "1歳〜就学前のお子さまと保護者",
                requiresReservation = false,
                tags = listOf(EventTag.MAKE, EventTag.LISTEN),
                primarySourceUrl = "https://www.city.maebashi.gunma.jp/kosodate/jidokan/kasukawa.html",
            ),

            // 14. ふじみ児童館：保健師さんの発達・栄養おしゃべり相談室
            ChildEvent(
                id = "evt_fujimi_health_talk",
                facilityId = "fujimi_jidoukan",
                dedupKey = "fujimi_jidoukan:${dateInMonth(25)}:保健師栄養士さんと気軽に子育ておしゃべり広場",
                title = "保健師・栄養士さんと気軽に子育ておしゃべり広場",
                summary = "お子さまを遊ばせながら、地域の保健師さん・管理栄養士さんに食事や生活リズム、ことばの発達などを個別・グループで相談できます。",
                eventDate = dateInMonth(25),
                startTime = LocalTime(10, 0),
                endTime = LocalTime(11, 30),
                venueName = "ふじみ児童館",
                address = "前橋市富士見町田島866番地1",
                minAgeMonths = 0,
                maxAgeMonths = 71,
                isAgeAmbiguous = false,
                targetAgeRawText = "0歳〜未就学児と保護者",
                requiresReservation = false,
                tags = listOf(EventTag.TALK),
                primarySourceUrl = "https://www.mae-shakyo.or.jp/kosodate/fujimi_soudan.html",
                subSourceUrls = listOf(
                    "https://www.city.maebashi.gunma.jp/kosodate/jidokan/fujimi.html",
                ),
            ),

            // 15. 大胡福祉サービスセンターいこいの家：社協地域サロン（対象年齢不明確イベント3）
            ChildEvent(
                id = "evt_oogo_shakyo_salon_ambiguous",
                facilityId = "oogo_ikoi",
                dedupKey = "oogo_ikoi:${dateInMonth(27)}:おおご世代間交流影絵シアターと昔あそびの会",
                title = "おおご世代間交流「影絵シアターと昔あそびの会」",
                summary = "地域のボランティアによる影絵上演と、お手玉・こま回し・おりがみなどの昔あそび体験。親子でゆっくり過ごせます。",
                eventDate = dateInMonth(27),
                startTime = LocalTime(10, 0),
                endTime = LocalTime(11, 30),
                venueName = "大胡福祉サービスセンターいこいの家",
                address = "前橋市大胡町",
                minAgeMonths = null,
                maxAgeMonths = null,
                isAgeAmbiguous = true,
                targetAgeRawText = "地域の親子（年齢不問）",
                requiresReservation = false,
                tags = listOf(EventTag.WATCH, EventTag.TALK),
                primarySourceUrl = "https://www.mae-shakyo.or.jp/kosodate/oogo_ikoi_salon.html",
            ),

            // 16. 前橋市児童文化センター：おやこ科学工作＆サイエンスショー
            ChildEvent(
                id = "evt_jidoubunka_science_show",
                facilityId = "jidoubunka",
                dedupKey = "jidoubunka:${dateInMonth(28)}:くるくる空飛ぶタネ工作と空気砲サイエンスショー",
                title = "くるくる空飛ぶタネ工作＆空気砲サイエンスショー",
                summary = "大きな空気砲の実験ショーを見たあと、折り紙とストローでくるくる回る空飛ぶタネのおもちゃを作って飛ばします。",
                eventDate = dateInMonth(28),
                startTime = LocalTime(10, 30),
                endTime = LocalTime(11, 30),
                venueName = "前橋市児童文化センター",
                address = "前橋市西片貝町五丁目8番地",
                minAgeMonths = 36,
                maxAgeMonths = 107,
                isAgeAmbiguous = false,
                targetAgeRawText = "3歳〜小学2年生と保護者",
                requiresReservation = true,
                tags = listOf(EventTag.MAKE, EventTag.WATCH, EventTag.MOVE),
                primarySourceUrl = "https://www.city.maebashi.gunma.jp/soshiki/kyoiku/jidobunka/science_show.html",
                subSourceUrls = listOf(
                    "https://www.instagram.com/p/maebashi_jidoubunka_science/",
                    "https://igoo.info/events/jidoubunka-science-show",
                ),
            ),

            // 17. 当日開催（Debug シード専用）：モーダル最大文字数パターン確認用（全項目上限・約2,430文字）
            ChildEvent(
                id = "evt_debug_max_summary_length",
                facilityId = "chuo_kominkan",
                dedupKey = "chuo_kominkan:${referenceDate}:最大文字数パターン確認用イベント",
                title = "【表示確認用】最大文字数パターン（全項目上限・約2,430文字）",
                summary = buildMaxLengthPreviewSummary(),
                eventDate = referenceDate,
                startTime = LocalTime(10, 0),
                endTime = LocalTime(12, 0),
                venueName = "前橋市中央公民館",
                address = "前橋市本町二丁目12番1号 前橋プラザ元気21 3階",
                minAgeMonths = 0,
                maxAgeMonths = 179,
                isAgeAmbiguous = false,
                targetAgeRawText = "0歳〜中学3年生と保護者（最大文字数確認用）",
                requiresReservation = true,
                tags = listOf(EventTag.MOVE, EventTag.MAKE, EventTag.LISTEN, EventTag.WATCH, EventTag.TALK),
                primarySourceUrl = "https://www.city.maebashi.gunma.jp/kosodate_kyoiku/index.html",
                subSourceUrls = listOf(
                    "https://www.igoo.info/",
                    "https://kosodate-hiroba.jp/",
                ),
            ),
        )
    }

    private fun truncateForSeed(text: String, maxChars: Int): String {
        if (text.length <= maxChars) return text
        return text.take(maxChars).trimEnd().trimEnd('…') + "…"
    }

    /**
     * クローラー `_build_city_summary` の各項目上限（本文800・時間200・定員180・費用250・持ち物400・補足300・申込300）を
     * すべて満たした理論最大サイズ（約2,430文字）の概要文を生成する。
     */
    internal fun buildMaxLengthPreviewSummary(): String {
        val bodyBase = buildString {
            appendLine("【最大文字数パターン確認用イベント】クローラーの _build_city_summary 上限値（本文800・時間200・定員180・費用250・持ち物400・補足300・申込300文字）すべてが上限に達した場合のスクロール量・視認性を確認するためのデバッグ用シードデータです。")
            appendLine("前橋市内の子育て世帯が親子で参加できる体験型プログラム・ワークショップ・相談コーナー・絵本の読み聞かせ・リズム遊び・クラフト制作・地域交流サロンなどを1日を通して開催します。初めて参加されるご家族や兄弟姉妹での参加も歓迎しています。")
            appendLine("回 / 日時 / プログラム内容")
            appendLine("1 / 第1週 午前10時〜正午 / はじめての親子ふれあい遊び・自己紹介・子育て情報交換会")
            appendLine("2 / 第2週 午前10時〜正午 / 季節の制作ワークショップ・手形足形アート・おしゃべりサロン")
            appendLine("3 / 第3週 午前10時〜正午 / リトミック＆親子体操・助産師・保育士による個別子育て相談")
            appendLine("4 / 第4週 午前10時〜正午 / 絵本の読み聞かせ・大型絵本シアター・記念写真撮影・まとめ")
            append("会場内には授乳室・おむつ替えスペース・ベビーカー置き場・キッズスペースを完備しています。途中入退室や水分補給も自由に行えますので、子どものペースに合わせて無理なくご参加ください。雨天・荒天時は屋内プログラムへ切り替えて実施いたします。駐車場は台数に限りがあるため、公共交通機関や乗り合わせでのご来場にご協力をお願いいたします。なお、感染症の流行状況や気象警報の発令等により、開催内容の変更や延期・中止となる場合がありますので、当日はお出かけ前に必ず前橋市公式ホームページまたは主催者ページで最新情報をご確認ください。地域の子育て支援スタッフやボランティアが常駐しており、初めての方でも安心して過ごせる雰囲気づくりを心がけています。")
        }
        val timeBase = "(1) 0歳〜1歳児の部 10時00分から11時00分 / (2) 2歳〜3歳児の部 11時30分から12時30分 / (3) 未就学児・兄弟同伴の部 13時30分から15時00分 / (4) 小学生ワークショップの部 15時30分から17時00分 ※各回開始15分前より会場受付を開始します。混雑時は入場制限を行う場合がありますので時間に余裕を持ってお越しください。"
        val capacityBase = "各回 先着20組（保護者同伴・兄弟姉妹の同席可）※定員を超えた場合は市内在住・在勤・在学の方を優先のうえ抽選となります。キャンセル待ちは各回5組まで受け付けます。当選・落選の結果は開催日の5日前までにメールまたは郵送にて順次ご案内いたします。"
        val feeBase = "参加費無料（ただしクラフト制作の材料費・テキスト代として1組あたり500円を初回受付時に現金にて集金します。兄弟追加1名につき材料費200円。お釣りのないようご準備ください。館内駐車場は2時間まで無料、以降30分ごとに100円がかかります。駐車券を必ず受付窓口までお持ちください。）"
        val belongingsBase = "お出かけに必要な持ち物の目安です。 ・着替え一組 ・オムツ2〜3枚 ・おしりふき ・使用済みオムツ入れビニール袋 ・ガーゼハンカチやハンドタオル ・バスタオルなど大きめのタオル1枚 ・タオルの下に敷くレジャーシート ・水分補給用のお茶や水筒 ・お気に入りのおもちゃ ・母子健康手帳 ・健康手帳 ・粉ミルク ・調乳用のお湯 ・哺乳瓶（必要な人） ・動きやすく汚れてもよい服装 ・室内履き（上履き・スリッパ） ・外履きを入れる靴袋 ・筆記用具 ・制作作品を持ち帰るための大きめのエコバッグや手提げ袋 ・マスク（必要に応じて） ・駐車券（車でお越しの方） ※持ち物にはすべてお名前の記入をお願いいたします。会場内での紛失・取り違え防止にご協力ください。"
        val notesBase = "会場に専用の更衣室はございませんので、あらかじめ動きやすい服装でご参加ください。ヨガマットやバスタオルの貸出は数に限りがあります（先着15枚・申込時にご希望をお知らせください）。館内での写真・動画撮影は他の方のプライバシーに配慮し、SNS等への無断投稿はお控えください。発熱や体調不良がある場合は無理をせず参加をお控えいただき、キャンセルの際は開催前日までに主催者ページ記載の連絡先へご連絡をお願いいたします。"
        val registrationBase = "開催日の前月1日（月曜日）午前9時から開催日5日前（金曜日）午後5時まで、前橋市公式ホームページ内の専用申込フォームよりお申し込みください。窓口およびはがきでの受付も行っております。申込の際は参加者全員の氏名・ふりがな・生年月日・参加希望時間帯・アレルギーの有無等をご入力ください。定員に達し次第受付を終了する場合があります。最新の空き状況は公式ページをご確認ください。"

        val body = truncateForSeed(bodyBase, 800)
        val metaLines = listOf(
            "時間: ${truncateForSeed(timeBase, 200)}",
            "定員: ${truncateForSeed(capacityBase, 180)}",
            "費用: ${truncateForSeed(feeBase, 250)}",
            "持ち物: ${truncateForSeed(belongingsBase, 400)}",
            "補足: ${truncateForSeed(notesBase, 300)}",
            "申込: ${truncateForSeed(registrationBase, 300)}",
        )
        return "$body\n\n${metaLines.joinToString("\n")}"
    }
}
