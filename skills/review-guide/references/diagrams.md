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
| PR 全体の構成（`about.diagram`） | `flowchart LR` | 変更点（スライド）が触る部分のつながりを描く。ノードは変更点の数くらいにとどめる |

## 差分の色分け

PR の前と後で2つの図を描かず、PR の後の形を1つの図に描き、PR で変わったところにだけ色を付ける。消えたものも図に残し、削除の色を付ける。

| クラス | 意味 | 見え方 |
| --- | --- | --- |
| `added` | PR で追加したもの | 緑 |
| `removed` | PR で削除したもの | 赤の点線 |
| `changed` | PR で中身や設定を変えたもの | 黄 |

色はテンプレートが画面のテーマに合わせて付け、使ったクラスの凡例も図の下に出す。`classDef`・`style`・`linkStyle` は書かない。

| 図の種類 | 書き方 |
| --- | --- |
| `flowchart` | ノードは `C[Cache]:::added`。矢印は `H e1@--> C` のように ID を付け、`class e1 added` で色を付ける（`class e1,e2 removed` のようにまとめてもよい） |
| `stateDiagram-v2` | 状態は `class review added`。遷移の矢印には色を付けられないので、ラベルに「（新規）」などと書く |
| `sequenceDiagram` | 変わったメッセージを `rect added` 〜 `end` で囲む |
| `classDiagram`・`erDiagram` | 色は付けられない。名前やコメントに「（新規）」などと書く |

- 色を付けるのは、そのスライドの差分で変わったものだけにする。変わっていないものは、つながりを示すのに要る分だけ描く
- 図のほとんどが新しいもの（新しいモジュールの追加など）は色を付けず、caption に「すべて新規」と書く
- 構造が大きく入れ替わって1つの図に重ねられないときだけ、前と後を `subgraph` で左右に並べる。`前 ~~~ 後` の見えない線でつなぐと、前が左に来る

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
  G -->|見つかった| T{ttl を超えたか}:::added
  T e1@-->|超えた| L
  T e2@-->|超えていない| N[処理を続ける]
  class e1,e2 added
```

### キャッシュを挟む（`flowchart LR`）

```mermaid
flowchart LR
  H[Handler] e1@--> C[Cache]:::added
  C e2@--> D[(DB)]
  H e3@-.-> D
  class e1,e2 added
  class e3 removed
```

### サービスのあいだのやり取り（`sequenceDiagram`）

```mermaid
sequenceDiagram
  participant C as クライアント
  participant A as API
  participant Q as ジョブのキュー
  C->>A: POST /exports
  rect added
    A->>Q: enqueue(ExportJob)
    A-->>C: 202 Accepted
  end
  rect removed
    A-->>C: 200 OK（同期で返していた）
  end
```

### 状態の遷移（`stateDiagram-v2`）

```mermaid
stateDiagram-v2
  [*] --> draft
  draft --> review: 提出（新規）
  review --> draft: 差し戻し（新規）
  review --> published: 承認（新規）
  draft --> published: 公開
  published --> archived: 公開終了
  class review added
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

## インフラの変更

Terraform、Kubernetes のマニフェスト、CI の設定などの差分では、リソースどうしのつながりと権限が、差分だけでは追いにくい。リソースの種類と名前（`aws_lb.api` など）は差分のとおりに書く。追加・削除・変更したリソースや通信、権限には、コードと同じく色を付ける。

### 場面と図の種類

| 場面 | 図の種類 | 描くもの |
| --- | --- | --- |
| ネットワークの構成が変わる（VPC、サブネット、セキュリティグループ、ロードバランサー） | `flowchart LR` と `subgraph` | VPC やサブネットを `subgraph` に、リソースをノードにする。通信の向きを矢印に、ポートやプロトコルを矢印のラベルにする |
| 権限が変わる（IAM のロールとポリシー、Kubernetes の RBAC） | `flowchart LR` | 主体 → ロール → 対象のリソースの順に並べ、許可する操作（`s3:GetObject` など）を矢印のラベルにする。広がった権限は `added`、狭まった権限は `removed` にする |
| リクエストの経路が変わる（DNS、CDN、Ingress、Service） | `flowchart LR` | 利用者から処理するところまでを、通る順に並べる。経路が分かれるところは条件（パス、ホスト名）を矢印のラベルにする |
| リソースの作り直し・移動がある（`moved`、`import`、モジュールの分割、state の移動） | `flowchart LR` | 前と後のアドレスを左右に並べ、同じリソースを矢印でつなぐ。作り直しになるものは、前のアドレスを `removed`、後のアドレスを `added` にし、ラベルに「再作成」と書く |
| デプロイやパイプラインの流れが変わる（CI のジョブ、承認、環境の順） | `flowchart LR` | ジョブや環境をノードに、`needs` などの依存を矢印にする。手動の承認はひし形にする |
| 切り替えの手順が分かれる（ブルーグリーン、カナリア、移行の段階） | `stateDiagram-v2` か `sequenceDiagram` | 段階を状態に、切り替えの条件を遷移のラベルにする。誰がいつ何をするかが大事なら `sequenceDiagram` にする |

### 図にしないもの

- タグ、説明、変数の既定値だけの変更
- プロバイダーやモジュールのバージョンの更新、lock ファイルの変更
- 1つのリソースの中で閉じる設定値の変更（インスタンスのサイズ、保持期間など）。差分を読めば分かる
- `terraform plan` の結果がないと分からないこと。作り直しになるかどうかは、差分（`moved` ブロック、作り直しになると分かっている属性の変更など）から言えるときだけ書く

### 例

#### ネットワークの構成（`flowchart LR` と `subgraph`）

```mermaid
flowchart LR
  U[利用者] -->|443| LB[aws_lb.api]
  subgraph vpc["VPC"]
    subgraph pub["public サブネット"]
      LB
    end
    subgraph priv["private サブネット"]
      ECS["aws_ecs_service.api"]
      RDS[("aws_db_instance.main")]
    end
  end
  LB -->|8080| ECS
  ECS e1@-->|5432| RDS
  class e1 added
```

#### 権限（`flowchart LR`）

```mermaid
flowchart LR
  T["aws_ecs_task_definition.api"] --> R["aws_iam_role.api_task"]
  R -->|"s3:GetObject"| B["aws_s3_bucket.assets"]
  R e1@-->|"s3:PutObject"| B
  R e2@-->|"sqs:SendMessage"| Q["aws_sqs_queue.jobs"]
  class e1 added
  class e2 removed
```

#### リソースの移動（`moved`）

```mermaid
flowchart LR
  O1["aws_s3_bucket.logs"] -->|moved| N1["module.logging.aws_s3_bucket.this"]
  O2["aws_s3_bucket_policy.logs"]:::removed -.->|"moved なし（再作成）"| N2["module.logging.aws_s3_bucket_policy.this"]:::added
```

#### デプロイの流れ（`flowchart LR`）

```mermaid
flowchart LR
  P[plan] --> S[apply: staging]
  S e1@--> A{承認}:::added
  A e2@-->|承認| PR[apply: production]
  A e4@-->|却下| X[止める]:::added
  S e3@--> PR
  class e1,e2,e4 added
  class e3 removed
```
