---
name: review-guide
description: GitHub の PR の URL を受け取り、人間がレビューするための artifact（変更点ごとに差分をスライドのように見せるレビューガイド）を作る。PR の概要（背景と目的）の説明、行へのコメント、artifact の中から Claude への質問、コメントの JSON の書き出しができる。PR の URL を渡されて「レビューを手伝って」「レビューガイドを作って」「PR を読みやすくして」と頼まれたとき、または /review-guide で使う。artifact から書き出した JSON（"type": "review-guide/v1"）を貼られたときも、このスキルで PR にレビューコメントを付ける。
---

# review-guide

PR の差分を、意味のある変更点ごとに1枚ずつ見せる artifact を作る。レビュアーは差分の行にコメントを書き、最後に JSON をコピーしてこのセッションに貼る。それを受けて PR にレビューを付ける。

このスキルのディレクトリを `$SKILL` と書く（この SKILL.md があるディレクトリ）。

## 言語と文体

- artifact の言語は、利用者がこの会話で使っている言語にする。PR やリポジトリの言語ではない。plan.json の `lang` にその言語のコード（`ja`、`en`、`zh-Hans` など）を入れ、plan.json の文章もその言語で書く。利用者への報告も同じ言語にする
- 画面の固定の文言は `$SKILL/assets/i18n/<lang>.json` から入る（いまあるのは `ja` と `en`）。ない言語では、`en.json` の全キーをその言語に訳して plan.json の `ui` に入れる（build.py が足りないキーを知らせる）
- artifact は業務で使う道具として書く。口語やくだけた言い回し（「そもそも」「〜しない？」「アリ？」など）は使わず、簡潔で平易な書き言葉にする。plan.json の文章も同じ

## A. PR の URL を受け取ったとき

### 1. PR を取ってくる

作業ディレクトリは、scratchpad があればその中の `review-guide/<owner>-<repo>-<番号>`、なければ `/tmp/review-guide/<owner>-<repo>-<番号>` にする。

```bash
python3 $SKILL/scripts/fetch_pr.py <PR の URL> <作業ディレクトリ>
```

`pr.json`（メタデータ）、`diff.json`、`diff_annotated.txt`（hunk ごとに `[H1]` などの ID を付けた差分）、`context/`（ベースブランチの README・CLAUDE.md・AGENTS.md）ができる。`gh` が未ログインで失敗したら、`! gh auth login` を実行してもらう。

### 2. 全体を理解する

- `pr.json` の title・body・commits と、`context/` のファイルを読む
- `diff_annotated.txt` を全部読む。大きいとき（目安 3000 行以上）は Read で分けて読む。生成されたファイル（lock ファイル、翻訳のカタログ、project.pbxproj など）は細部まで読まなくてよいが、hunk ごとにどの変更に伴うものか（追加・削除された文言のキー、追加されたファイルの名前など）は確かめる
- 差分だけでは前提が分からないとき（変更された型が、ほかでどう使われているかなど）は、`gh api "repos/<owner>/<repo>/contents/<path>?ref=<headRefOid>" -H "Accept: application/vnd.github.raw"` や `gh search code` で周りのコードを読む。ローカルにそのリポジトリがあればそちらを読んでよい

ここで「この PR の目的」「PR の前はどう動いていたか」「どこが本質的な変更で、どこが付随する変更か」を説明できるようにする。

### 3. plan.json を書く

`$SKILL/references/plan-schema.md` を読み、`<作業ディレクトリ>/plan.json` を書く。要点:

- 概要（`about`）は、そのリポジトリでの作業が久しぶりのレビュアーに向けて書く。背景（`context`）では、この PR が触る領域が PR の前にどう動いていたかを書く
- スライドはファイルごとではなく意味のある変更ごとに分け、理解しやすい順に並べる（中心の変更 → 使う側 → 画面 → 文言・設定・ドキュメント → テスト）。4〜10枚くらい
- 画面に出す文章は最小限にする。summary は1文、points は3つまで、notes は本当に必要なところだけ
- hunk はそれぞれ、関係する変更点に入れる。生成されたファイルも `files` でまとめて1つの変更点に入れず、hunk ごとに割り当てる（翻訳のカタログで追加された文言は、その文言を使う変更点に入れる）
- 2つの変更が混ざった hunk（隣り合う文言のキーなど）は、両方の変更点に入れる
- 大きな削除や生成されたファイルは `collapsed` でたたむ

### 4. 組み立てる

```bash
python3 $SKILL/scripts/build.py <作業ディレクトリ>
```

`<作業ディレクトリ>/review.html` ができる。エラーが出たら plan.json を直す。「その他の変更」に入った hunk の警告が出たら、できるだけどこかのスライドに入れて組み立て直す。

### 5. 公開する

Artifact ツールで `review.html` を公開する。

- `capabilities: {"sample": {}}`（artifact の中から Claude に質問するため）
- `icon: "code"`、`description` は PR のタイトルを使った1文
- テンプレート（`$SKILL/assets/template.html`）は Artifact のページの決まり（テーマ、余白、CDN の制限）に合わせてあるので、デザインをやり直さない。Artifact ツールが artifact-design スキルの読み込みを求めたら読み込み、テンプレートはそのまま使う

公開したら、リンクと使い方を短く伝える:

- 左の一覧か ← → キーで変更点を移る。左の下半分はファイルの一覧で、上の欄（/ キー）でファイル名を検索すると、そのファイルを含む変更点とファイルに絞り込める
- 差分の行の ＋ でコメント（Shift を押しながら別の行の ＋ で範囲を選ぶ）。種類は 質問・変更依頼・提案・軽微な指摘・良い点
- 各変更点の下の「Claude に質問」で質問できる（入力欄の左下で回答するモデルを選べる。既定は閲覧者の Claude の設定。使えない環境では出ない）
- 最後の「レビューのまとめ」で JSON をコピーして、このセッションに貼る

コメントは閲覧者のブラウザに保存される（同じ head のあいだは、作り直しても残る）。

plan.json を直して作り直したときは、同じ `review.html` のパスで公開し直す（URL が変わらない）。

## B. 書き出した JSON を貼られたとき

`"type": "review-guide/v1"` の JSON が貼られたら、PR にレビューを付ける。

1. JSON を作業ディレクトリに `review.json` として保存する
2. 送る内容を確かめる（まだ送らない）:
   ```bash
   python3 $SKILL/scripts/post_review.py <作業ディレクトリ>/review.json
   ```
3. 結果を利用者に見せる。あわせて次のことをする:
   - kind が `question` のコメントで、差分とコードを読めば答えられるものは、答えの案も添える（送るのは利用者のコメントのまま）
   - 文面に分かりにくいところがあれば直す案を出す。直すかどうかは利用者が決める。直すことになったら review.json を書き換える
   - `claudeQA`（artifact の中で Claude に聞いたこと）は送らない。参考として読む
4. 利用者が送ってよいと言ったら送る:
   ```bash
   python3 $SKILL/scripts/post_review.py <作業ディレクトリ>/review.json --post
   ```
   - 本文の先頭に、artifact の言語での種類名（`[質問]` `[変更依頼]` など。良い点には付けない）が付く。付けたくないと言われたら `--no-prefix`
   - 結論（verdict）を変えるときは `--event COMMENT|APPROVE|REQUEST_CHANGES`
   - 自分の PR には APPROVE・REQUEST_CHANGES を付けられないので、スクリプトが COMMENT にする
   - 行に付けられなかったコメントは、スクリプトがレビュー本文に移して送る
5. 送ったレビューの URL を伝える

送る前に必ず利用者に確かめる。PR へのコメントはほかの人に見える。
