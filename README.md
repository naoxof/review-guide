# review-guide

GitHub の PR を人間がレビューするための artifact（レビューガイド）を作る、Claude Code のスキルです。PR の差分を、ファイルごとではなく意味のある変更点ごとに1枚ずつ見せます。

![概要のページ](docs/images/overview.png)

![変更点のページ](docs/images/slide.png)

## できること

- 概要: PR の背景・変更内容・重点確認事項・用語を、そのリポジトリでの作業が久しぶりのレビュアーにも分かるように示します
- 変更点ごとの差分: GitHub 風の差分を、変更点ごとに1枚ずつ見せます。1つのファイルが複数の変更点に出るときは、サイドバーから行き来できます
- Claude のレビュー: Claude も PR をレビューし、指摘を差分の行・ファイル・変更点・PR 全体のコメントとして出します。レビューの手順は、PR のリポジトリで決められた手順やスキルがあればそれを使い、なければ既定の観点を使います。指摘の文章は、Claude 全体の設定（`~/.claude/CLAUDE.md` など）や PR のリポジトリの設定に文章のルール（コメントの言語の指定を含む）があれば、それに従います。指摘は「コメントに採用」で自分のコメントにできます。頼めばレビューを省けます
- コメント: 差分の行・範囲・変更点全体にコメントを書けます。種類は、質問・変更依頼・提案・軽微な指摘・良い点です。コメントは閲覧者のブラウザに保存されます
- コメント一覧: 自分のコメントと Claude の指摘を、ページの右端に変更点ごとに並べます。項目を押すとその場所に移ります。上の「コメント」ボタンで開閉できます
- Claude への質問: 各変更点の下から、その変更点について Claude に質問できます。回答するモデルの性能も選べます
- ファイル名の検索: サイドバーの上の欄で、変更点とファイルの一覧を絞り込めます
- 書き出し: コメントを JSON でコピーできます

画面の言語は、利用者が Claude Code との会話で使っている言語に合わせます（画面の固定の文言は、いまは日本語と英語を用意しています）。

このスキルが受け持つのは、artifact を作るところまでです。GitHub には何も書き込みません。書き出した JSON の使い道（PR へのレビューの送信など）は、利用者が決めます。

## 必要なもの

- Claude Code（Artifact を公開できる環境）
- Python 3.9 以上
- PR を取得する手段（`gh` など）。PR はリポジトリ既定の方法で取得します

## インストール

次のどれかの方法で入れます。

### Claude Code のプラグインとして入れる

Claude Code で次のコマンドを実行します。

```
/plugin marketplace add naoxof/review-guide
/plugin install review-guide@review-guide
```

Claude Code 2.1.275 以降なら、次の1行でも入れられます。

```
/plugin install review-guide --marketplace naoxof/review-guide
```

プラグインとして入れたときは、スキルを `/review-guide:review-guide` で呼び出します。

### npx skills で入れる

```bash
npx skills add naoxof/review-guide
```

### gh skill で入れる

GitHub CLI の `gh skill`（プレビュー版）で入れます。

```bash
gh skill install naoxof/review-guide review-guide --agent claude-code --scope user
```

### 手で入れる

```bash
git clone https://github.com/naoxof/review-guide.git
ln -s "$(pwd)/review-guide/skills/review-guide" ~/.claude/skills/review-guide
```

## 使い方

Claude Code で PR の URL を渡して頼みます。

```
/review-guide https://github.com/<owner>/<repo>/pull/<番号>
```

「この PR のレビューガイドを作って」のように頼んでも使われます。Claude のレビューが要らないときは、「レビューなしで」のように添えます。

Claude は次の順に進め、最後に artifact のリンクを返します。

1. PR のメタデータと差分を取得し、`pr.json` と `pr.diff` に保存する
2. `build.py --annotate` で差分を hunk に分け、PR 全体を読む
3. 変更点の分け方と説明を `plan.json` に書く
4. PR をレビューし、指摘を `review.json` に書く（省くように頼まれたときは飛ばす）
5. `build.py` で `review.html` を組み立てる
6. artifact として公開する

特に指定がなければ、1〜5 はサブエージェントが行い、メインの会話は公開と報告だけを受け持ちます。差分を読む作業でメインの会話のコンテキストを使い切らないようにするためです。

PR の URL を渡してから、PR にレビューコメントを返すまでの流れは次のとおりです。灰色で囲んだ部分はこのスキルの範囲外で、書き出した JSON の使い道の一例です。

```mermaid
sequenceDiagram
    actor R as レビュアー
    participant C as Claude Code
    participant G as GitHub
    participant A as artifact

    R->>C: /review-guide <PR の URL>
    C->>G: PR のメタデータと差分を取得する
    G-->>C: pr.json・pr.diff
    Note over C: build.py --annotate で hunk に分け、PR 全体を読む
    Note over C: plan.json を書く
    opt レビューを省くように頼まれていないとき
        Note over C: リポジトリの手順で PR をレビューし、review.json を書く
    end
    Note over C: build.py で review.html を組み立てる
    C->>A: review.html を公開する
    C-->>R: artifact のリンク
    R->>A: 変更点を順に読み、差分の行にコメントを書く
    opt Claude の指摘があるとき
        R->>A: 指摘を読み、必要なものを自分のコメントに採用する
    end
    opt 分からないところがあるとき
        R->>A: 変更点について Claude に質問する
        A-->>R: Claude の回答
    end
    R->>A: 「レビューのまとめ」で総評と判定を書く
    A-->>R: コメントの JSON をコピーする
    rect rgba(128, 128, 128, 0.15)
        R->>C: JSON を渡し、PR へのレビューの送信を頼む
        C->>G: レビューコメントを送信する
    end
```

## ファイル

| パス | 内容 |
| --- | --- |
| `skills/review-guide/SKILL.md` | Claude が読む手順 |
| `skills/review-guide/references/plan-schema.md` | `plan.json` の書き方 |
| `skills/review-guide/references/review.md` | Claude のレビューの手順と `review.json` の書き方 |
| `skills/review-guide/scripts/build.py` | 差分を hunk に分け、`plan.json`・`review.json` と合わせて `review.html` を組み立てる |
| `skills/review-guide/assets/template.html` | レビューガイドの画面 |
| `skills/review-guide/assets/i18n/` | 画面の固定の文言（`ja.json`、`en.json`） |
| `.claude-plugin/` | Claude Code のプラグインとマーケットプレイスの定義 |

## 制約

- シンタックスハイライトは、highlight.js の標準の言語の組み合わせに入っている言語だけに付きます
- Claude への質問は、artifact から Claude に質問できる環境でだけ表示されます

## ライセンス

MIT License です。詳しくは [LICENSE](LICENSE) を見てください。
