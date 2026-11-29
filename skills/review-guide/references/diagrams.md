# 図の選び方

`diagram` に描く図の種類を決めるときの目安。決まりではないので、PR に合わなければ別の描き方にしてよい。図を付けるかどうかと書き方の決まりは、`plan-schema.md` の「図」にある。

## 場面と図の種類

| 場面 | 図の種類 | 描くもの |
| --- | --- | --- |
| 条件の分岐や処理の順序が変わる | `flowchart TD` | 判定をひし形に、処理を四角にする。変わった分岐のラベルに条件を書く |
| 処理が複数の関数・モジュールにまたがる | `flowchart LR` | 関数やモジュールをノードに、呼び出しやデータの受け渡しを矢印にする |
| サービス・API・ワーカーのあいだのやり取りが変わる | `sequenceDiagram` | 登場するものを `participant` に、呼び出しと応答を時系列で並べる。非同期の処理は点線の矢印で描く |
| 再試行・タイムアウト・キャッシュの有無で流れが分かれる | `sequenceDiagram` と `alt`・`opt`・`loop` | 分かれる部分だけを `alt` などで囲む |
| ステータスや画面の状態が増える、遷移が変わる | `stateDiagram-v2` | 状態をノードに、遷移のきっかけ（イベント、操作）を矢印のラベルにする |
| 型の継承・実装の関係や、型がフィールドに持つ型が変わる | `classDiagram` | 変わった型と、その直接の相手だけを描く。メンバーは変更点に関係するものだけにする |
| テーブルやスキーマの関係が変わる | `erDiagram` | テーブルと関係の多重度を描く。カラムは追加・変更したものとキーだけにする |
| PR の前と後で構造が変わる | `flowchart` と `subgraph` | 前と後を `subgraph` で左右に並べる（`前 ~~~ 後` の見えない線でつなぐと、前が左に来る）。前後で同じものは同じ名前にし、新しいノードのラベルに「新規」と書く |
| PR 全体の構成（`about.diagram`） | `flowchart LR` | 変更点（スライド）が触る部分のつながりを描く。ノードは変更点の数くらいにとどめる |

## 図にしないもの

- 1つの関数の中で閉じる変更。差分を読めば分かる
- 文言・設定・依存の更新、名前の変更、テストの追加
- 手順や項目の並びだけのもの。summary か points に書く
- 差分から確かめられない動き。図は差分と周りのコードで確かめたことだけで描く

## 例

### 条件の分岐（`flowchart TD`）

```mermaid
flowchart TD
  R[リクエスト] --> G{"SessionStore.get()"}
  G -->|見つからない| L[ログイン画面へ]
  G -->|見つかった| T{ttl を超えたか}
  T -->|超えた| L
  T -->|超えていない| N[処理を続ける]
```

### サービスのあいだのやり取り（`sequenceDiagram`）

```mermaid
sequenceDiagram
  participant C as クライアント
  participant A as API
  participant Q as ジョブのキュー
  C->>A: POST /exports
  A->>Q: enqueue(ExportJob)
  A-->>C: 202 Accepted
  alt 成功
    Q-->>A: 完了を通知
  else 失敗
    Q->>Q: 3回まで再試行
  end
```

### 状態の遷移（`stateDiagram-v2`）

```mermaid
stateDiagram-v2
  [*] --> draft
  draft --> review: 提出
  review --> draft: 差し戻し
  review --> published: 承認
  published --> archived: 公開終了
```

### PR の前と後（`flowchart` と `subgraph`）

```mermaid
flowchart LR
  subgraph 前
    direction TB
    A1[Handler] --> B1[(DB)]
  end
  subgraph 後
    direction TB
    A2[Handler] --> C2["Cache（新規）"] --> B2[(DB)]
  end
  前 ~~~ 後
```

### テーブルの関係（`erDiagram`）

```mermaid
erDiagram
  users ||--o{ sessions : has
  sessions {
    string id PK
    string user_id FK
    datetime expires_at "新規"
  }
```
