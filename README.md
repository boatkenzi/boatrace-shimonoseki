# boatrace-shimonoseki

ボートレース下関公式データ収集・検証・日次アーカイブ。芦屋版（boatrace-ashiya）の保存・検証基準を下関（場コード19）に移植したもの。

## 収集の原則

- 項目ごとに `value` / `status` / `source` / `collected_at` / `phase` を保存する。
- 未確認値は補完しない。取れなかった項目は `missing` / `partial` のまま理由を残す。
- 日付・場・レース・艇番・登録番号・選手名を照合し、合わない画面の値は使わない。
- レース前項目（前日コメント・得点率・得点率早見・得点率ランキング）は朝の値を凍結し、レース後の値で上書きしない。
- オッズ・直前情報（安定板・新プロペラ）・結果・払戻は全国公式（boatrace.jp）で補助照合する。
- 過去365日の場・選手統計、風・波の傾向は公式競走成績から自作集計し、対象日より前のレースだけを使う（先読みなし）。
- 欠場は結果の「欠」、または展示タイムと3連単オッズの空欄が同じ艇だけにそろったときだけ判定する。
- 締切前に取れたオッズは `odds_before` に別に残す（欠損率には数えない）。

## 自動実行

下関はナイター・ミッドナイト開催があるため、大村・若松型の時刻にする。

- 毎日 9:00 JST: `morning`（当日分の出走表まわり。前日に未完のレースがあれば先に取り直す）
- 毎日 23:00 JST: `archive`（当日分の展示・オッズ・結果。結果がまだのレースは10分おきに最大2回取り直す）
- 手動実行（workflow_dispatch）: `date` / `race` / `phase` を指定できる。`phase` は live / prefetch / morning / archive / night。
- 過去成績の一括取得（backfill ワークフロー）: 最初の1回だけ手動で実行し、過去365日分の公式競走成績を `stats/` に保存する。

結果は `data/YYYY-MM-DD.json` に保存され、GitHub Actions が自動でコミットする。

## 実装項目（47項目）

朝までに出る項目（17）:
`entry`（出走表）/ `racer_stats`（全国・当地勝率、平均ST等）/ `motor_rate`（モーター・ボート番号と2連対率、優出・優勝回数）/ `comments`（前日コメント）/ `motor_history`（モーターの前節〜3節前）/ `motor_previous_evaluation`（モーター評価の印コードと前節使用者）/ `ability`（能力指数・枠番相性・スタート力）/ `meeting_results`（節間成績。対象レースより前だけ）/ `reporter_prediction`（前日予想の進入・フォーカス・印コードと、信頼度つきのもう一つの予想表）/ `course_last10`（枠番別過去10走）/ `course_stats`（進入コース別選手成績）/ `score_rate`（得点率・順位）/ `qualification_scenarios`（得点率早見）/ `recent_meetings`（全国・当地の過去3節）/ `pre_inspection_time`（前検タイム）/ `score_ranking`（得点率ランキング）/ `leg_evaluation`（モーター評価の出足・伸足・回足）

直前・レース後の項目（18）:
`meeting_st`（今節平均ST・スタート順）/ `exhibition_st`（展示ST）/ `entry_order`（進入順）/ `exhibition_time` / `lap_time`（一周）/ `turn_time`（まわり足）/ `straight_time`（直線）/ `tilt` / `parts`（部品交換）/ `exhibition_weather`（水面気象。観測時点ラベルつき）/ `start_exhibition_evaluation`（進入・展示ST・S/Dの実測値のみ）/ `odds`（3連単120通り）/ `result` / `payout`（3連単払戻）/ `race_weather` / `expert_prediction`（直前予想）/ `latest_comments`（コメント履歴の最新）/ `exhibition_rating`（展示評価。下関公式に欄がないため常に欠損＋理由）

追加項目（12）:
`venue_course_stats`（下関のコース別傾向・過去365日）/ `racer_techniques`（選手の決まり手・過去365日）/ `extra_rates`（体重・3連率等）/ `field_ranks`（6艇内の順位）/ `course_fixed`（進入固定）/ `stabilizer`（安定板使用）/ `new_propeller`（新プロペラ）/ `venue_wind_stats`（風・波ごとの傾向）/ `wind_match`（展示時の風に合う傾向）/ `scratched`（欠場判定）/ `period_stats`（期間ごとのコース別成績。公式競走成績から自作集計）/ `qualification_battle`（勝負駆け。公式得点率ランキングと公式得点率早見から計算。18位を準優の線とみなす目安。予選終了後は欠損）

## 下関特有の項目

公式画面で確認できたものだけを入れている（2027-01-01に実画面で確認）。

- `expert_prediction`: 直前情報タブの「直前予想」（見出し・フォーカス・解説文）と「ピット解説情報」。ピット解説が「更新までお待ちください」の間は値なしにする。
- `score_ranking`: 得点率ランキングページ。順位・得点率・得点・減点・出走回数・節間成績と、条件欄（準優進出バトル等の公式表示）をそのまま保存する。開催名も一緒に残す。
- `pre_inspection_time`: モーター抽選結果・前検タイムランキング。前検タイムとモーター・ボート番号、2連対率。
- `recent_meetings`: 出走表タブの全国成績・当地成績（過去3節）。
- `latest_comments`: 選手コメント表の履歴（日付つき）のうち対象日以前で最も新しいもの。前日コメント欄（`comments`）とは別に持つ。
- オリジナル展示データ（一周・まわり足・直線）は下関独自計測値。公式欄が `--.--` の日は欠損のままにする。

## 未対応・注意

- 潮位は収集していない（下関は海水プールで潮位情報はあるが、公式スマホ画面で安定して読める形を確認できていない）。
- モーター評価の印は `leg_evaluation` に記号で保存する（ico_1=◎、2=○、3=×、4=△を2027-01-02に実画像で確認。唐津とは3と4が逆）。`motor_previous_evaluation` には従来どおりコードも残す。予想の印はコードのまま。
- `exhibition_rating`（展示評価1〜7）は下関公式の直前情報・スタート展示・オリジナル展示のどこにも欄がない（2027-01-02実測）ため、項目だけ用意して常に `missing`＋理由を記録する。
- 芦屋版の `pit_report`（選手コメントの別名）は下関では同一性を確認できていないため入れていない。
- 風向きの対応（追い風・向い風・横風）は、公式表示で確認できた北西＝右横風と水面の向きから決めている。展示気象に公式の表示が付いていれば毎回突き合わせ、違うときは `wind_match` を使わない。
- 進入コース別成績・得点率ランキング・前検タイムは当日の節のページしかないため、対象日がその節に含まれない日は欠損になる（別の日の値を代用しない）。
- 予想の的中は保証しない。データ収集と検証のための道具である。

## ローカル実行

```bash
python -m pip install -r requirements.txt
python -m playwright install chromium  # google-chrome がある環境では不要
python -m unittest discover -s tests -v
python collector.py --phase morning            # 当日分
python collector.py --phase live --race 1      # 1レースだけ
python collector.py --phase archive --unfinished --date 2027-01-01
python collector.py --check-unfinished --date 2027-01-01
```
