# Peace Mind

学生向けのメンタルヘルス支援 Web アプリです（Django 5.2）。

- **セルフチェック**：ストレス・うつ（PHQ-9）・不安（GAD-7）の質問に答えて、結果を確認できる
- **セルフケア**：呼吸ガイドなどのセルフケアページ
- **AI チャット**：ブラウザの中だけで動く AI（Transformers.js。端末の性能に合わせてモデルを自動で選ぶ）。会話内容はサーバーに送られない
- **教員への匿名相談**：学生は匿名コード（例 `学生 #A3F9C2E1`）のまま先生とやり取りできる
- **多言語対応**：日本語と英語。言語メニューにはネパール語・ベトナム語・中国語（簡体）・韓国語・ミャンマー語・インドネシア語もあるが、翻訳がまだないので日本語で表示される

アカウントが必要なのは匿名相談だけです。それ以外の機能はログインしなくても使えます。

---

## 動かし方

Python 3.11 以上で動きます（3.12 でテスト済み）。

```bash
cd peace-mind/peace

# 1. 仮想環境を作ってライブラリを入れる
python -m venv .venv
source .venv/bin/activate        # Windows は .venv\Scripts\activate
pip install -r requirements.txt
python tools/fetch_wasm.py       # AI チャットの WASM（約40MB）を取ってくる。Git には入っていない

# 2. 設定ファイルを作り、下の「.env で書き換える所」の 2 行を直す（必須）
cp .env.example .env             # Windows のコマンドプロンプトは copy .env.example .env

# 3. データベースを作り、管理者アカウントを作る（/admin/ に入るため・最初の 1 回だけ）
python manage.py migrate
python manage.py createsuperuser

# 4. 開発用のダミーデータを入れる（学生・教員・スタッフのテスト用アカウントと、架空の相談）
python manage.py seed_dev_data              # パスワードはランダムに作られて最後に表示される
#   python manage.py seed_dev_data --password <好きなパスワード>  でもよい

# 5. 開発サーバーを起動（データベースの更新も自動で行う）
python run.py dev
```

**`.env` で書き換える所（開発用）**

```bash
MAIL_BACKEND=console
DJANGO_ALLOWED_HOSTS=
```

- `MAIL_BACKEND=console`：メールを送らず、本文をターミナルに表示します。
- `DJANGO_ALLOWED_HOSTS=`：空にします。ひな形の `example.com` のままだと、どのページも `400 Bad Request` になります。

2 回目からは、仮想環境を有効にして `python run.py dev` を実行するだけです。止めるときは Ctrl+C を押します。

`seed_dev_data` が作るアカウント（メールアドレスはすべて `example.test` のダミー）:

| ロール | ログイン | 入れる画面 |
|---|---|---|
| 学生 | `student1@example.test` / `student2@example.test` | `/soudan/`（相談） |
| 教員 | `teacher1@example.test` / `teacher2@example.test` | `/soudan/teacher/`（受信箱） |
| スタッフ | `/admin/` にユーザー名 `counselor` | 管理画面・本人確認（`reveal_identity` 権限つき。superuser ではない） |

`seed_dev_data` は開発環境（`DEBUG=True`）でしか動きません。実在の人の名前・メールアドレス・相談内容は、開発用のデータにも使わないでください。

ブラウザで http://127.0.0.1:8000/ を開きます。`python manage.py runserver` でも今までどおり起動できます。

- 仮想環境は OS ごとに作ります。Windows で作ったものは WSL / Linux では動きません。
- 初めて起動したとき、`field_encryption.key` が自動で作られます。**消すと、保存済みの学生情報が読めなくなります。**
- `.env` に必須のメール設定がないと、足りない変数名を表示して起動を止めます。`.env.example` のダミー値のままなら起動できますが、メールは送られず、失敗したことがターミナルのログに出ます。SES なしでメールの本文を見たいときは、「[開発中にメールの本文を見る](#開発中にメールの本文を見る)」を参照してください。

使っている技術、外部サービス、保存する情報は [peace/README.md](peace/README.md#使っている技術と情報) にまとめています。

---

## フォルダ構成（入れ子になっている理由）

`peace` という名前が 2 回続くので分かりにくいですが、これは Django の標準の作り方です。

```
peace-mind/                  ← Git リポジトリのいちばん上（この README がある場所）
├── README.md
├── .gitignore               ← 仮想環境（venv/ .venv/）を Git に入れない設定
├── old/                     ← 使っていないファイルの置き場（中身は old/README.md）
└── peace/                   ← ★ Django プロジェクトのフォルダ。コマンドはここで実行する
    ├── run.py               ← ★ 起動スクリプト（開発 / 本番の切り替え）
    ├── manage.py            ← マイグレーションなどの入口
    ├── requirements.txt     ← 必要なライブラリ
    ├── tools/send_test.py   ← LINE 通知の設定確認とテスト送信
    ├── .env.example         ← 設定ファイルのひな形（コピーして .env を作る）
    ├── .gitignore
    ├── db.sqlite3           ← データベース（自動で作られる・Git には入れない）
    ├── field_encryption.key ← 開発用の暗号化キー（自動で作られる・Git には入れない）
    ├── staticfiles/         ← 本番用に集めた CSS/JS/画像（run.py prod が作る・Git には入れない）
    │
    ├── peace/               ← プロジェクト全体の「設定」パッケージ
    │   ├── settings.py      ← 設定（DB・言語・メール・暗号化キーなど）
    │   ├── urls.py          ← URL の入口（/admin/, /i18n/, /jsi18n/ 以外は mentalhealth へ）
    │   ├── wsgi.py / asgi.py
    │   └── __init__.py
    │
    └── mentalhealth/        ← アプリ本体（画面・機能はすべてここ）
        ├── urls.py          ← ページごとの URL
        ├── views.py         ← 各ページの処理
        ├── models.py        ← データベースの表
        ├── forms.py         ← 登録・ログイン・パスワード再設定のフォーム
        ├── services.py      ← 匿名相談の処理（送信回数の制限・通知メール）
        ├── password_reset.py← パスワード再設定の処理
        ├── mailer.py        ← メール送信の共通処理（Amazon SES）。メールはすべてここを通す
        ├── line_notify/     ← 先生への LINE 通知と LINE 連携（文面は messages.py）
        ├── line_views.py    ← LINE 連携の画面操作と、LINE からの Webhook の入口
        ├── questionnaires.py← セルフチェックの質問文と選択肢
        ├── auth_backends.py ← メールアドレスでログインするための仕組み
        ├── login_throttle.py← ログイン失敗が続いたときの一時ロック
        ├── crypto.py        ← 暗号化・復号
        ├── fields.py        ← 暗号化して保存する DB フィールド
        ├── i18n_extract.py  ← 翻訳漏れチェック用（テストから使う）
        ├── admin.py         ← 管理画面（/admin/）の設定
        ├── tests*.py        ← 自動テスト（全体・LINE・メール）
        ├── management/commands/
        │   ├── compile_translations.py ← 翻訳ファイル .po → .mo の変換
        │   ├── link_teacher_login.py   ← 教員のログインアカウント発行
        │   ├── seed_dev_data.py        ← 開発用のダミーデータを入れる
        │   ├── seed_teachers.py        ← 教員をまとめて登録する
        │   └── send_test_mail.py       ← テストメールを 1 通だけ送る
        ├── migrations/      ← DB の変更履歴（0004・0005 は教員の初期データ）
        ├── templates/mentalhealth/  ← HTML（_ で始まるものは部品）
        ├── static/mentalhealth/     ← css/calm.css、js/、photo/、favicon.svg
        ├── templatetags/calm_static.py ← CSS/JS の URL に更新時刻を付けるタグ
        └── locale/en/LC_MESSAGES/   ← 英語の翻訳ファイル
```

覚え方：

| フォルダ | 役割 |
|---|---|
| `peace-mind/` | リポジトリ全体 |
| `peace-mind/peace/` | Django プロジェクト。**`manage.py` があるのでコマンドはここで実行** |
| `peace-mind/peace/peace/` | 設定ファイル置き場（`settings.py`, `urls.py`） |
| `peace-mind/peace/mentalhealth/` | アプリ本体。**機能を直すときはほぼここ** |

---

## 起動スクリプト `run.py`

`peace-mind/peace/` で実行します。

| コマンド | 内容 |
|---|---|
| `python run.py dev` | 開発サーバー。ファイルを保存すると自動で再起動。エラー画面に詳細が出る（`DEBUG=True`） |
| `python run.py prod` | 本番サーバー（waitress）。設定チェック → `migrate` → `collectstatic` → 起動 |
| `python run.py check` | 本番設定に問題がないか確認だけする |
| `python run.py genkey` | 本番用の `DJANGO_SECRET_KEY` と `FIELD_ENCRYPTION_KEY` を作って表示する |

よく使うオプション：

| オプション | 内容 |
|---|---|
| `--port 8000` | ポート番号（環境変数 `PORT` でも指定できる） |
| `--host 127.0.0.1` | 待ち受けるアドレス（既定 `127.0.0.1`。prod で変えると Cloudflare Tunnel を通さずにアクセスできてしまう） |
| `--threads 8` | prod のみ。同時に処理するリクエスト数 |
| `--trusted-proxy 127.0.0.1` | prod のみ。cloudflared が接続してくる IP（既定 `127.0.0.1`） |
| `--skip-setup` | `migrate` / `collectstatic` を実行せずに起動する |
| `--local` | prod のみ。本番設定を自分の PC で試す（http://localhost で開ける・HTTPS なし） |

開発と本番の違い：

| | 開発（`dev`） | 本番（`prod`） |
|---|---|---|
| `DEBUG` | True | False（エラーの詳細は画面に出さない） |
| `SECRET_KEY` | ファイルに書かれた開発用の値 | 環境変数 `DJANGO_SECRET_KEY`（必須） |
| 公開するドメイン | `DJANGO_ALLOWED_HOSTS` が空なら localhost だけ | 環境変数 `DJANGO_ALLOWED_HOSTS`（必須） |
| 暗号化キー | なければ `field_encryption.key` を自動作成 | 環境変数 `FIELD_ENCRYPTION_KEY`（必須） |
| CSS / JS の配信 | runserver | WhiteNoise（ファイル名にハッシュを付けて圧縮） |
| HTTPS | なし | HTTP → HTTPS へ転送、Cookie は HTTPS のみ、HSTS |

---

## 本番で公開する手順

```bash
cd peace-mind/peace
pip install -r requirements.txt
python tools/fetch_wasm.py       # AI チャットの WASM。更新のデプロイでも毎回実行する（そろっていれば確認だけ）

# 1. 鍵を作る
python run.py genkey

# 2. .env に本番用の値を書く（.env.example の「本番用」の欄を参照）
#    DJANGO_SECRET_KEY / DJANGO_ALLOWED_HOSTS / DJANGO_CSRF_TRUSTED_ORIGINS /
#    FIELD_ENCRYPTION_KEY / SITE_BASE_URL / メールの設定

# 3. 設定を確認する（ERROR が出なければ OK）
python run.py check

# 4. 起動
python run.py prod
```

- **WASM を忘れない**：`python tools/fetch_wasm.py` を実行しないまま公開すると、起動はしますが、AI チャットのページだけが 500 エラーになります。「sha256 が違います」で止まったときは、公開せずに `docs/aichat-model-update.md` を見てください。
- **暗号化キーに注意**：開発中に登録した学生のデータを本番でも使うなら、`FIELD_ENCRYPTION_KEY` は新しく作らず、`field_encryption.key` の中身をそのまま使います。鍵が違うと保存済みのデータを読めなくなります。
- **Cloudflare Tunnel で公開します。** HTTPS は Cloudflare が受け持ちます。
  - `run.py prod` は `127.0.0.1:8000` でだけ待ち受けます。同じマシンの cloudflared（トンネル）以外からは 8000 番に直接つながりません。
  - cloudflared の設定（`config.yml` の `ingress`）では、`service: http://127.0.0.1:8000` を指定します。
  - cloudflared（`127.0.0.1`）が付ける `X-Forwarded-For` と `X-Forwarded-Proto` だけを信用します。これで、本当の接続元 IP（レート制限に使う）と、HTTPS で来たかどうかを受け取れます。
  - cloudflared を別のマシンや Docker コンテナで動かす場合は、`.env` の `WAITRESS_TRUSTED_PROXY` にその IP を書き、`WAITRESS_HOST` を cloudflared から届くアドレスにします。この場合はファイアウォールで、その IP 以外から 8000 番へのアクセスを止めてください。
- **自分の PC で本番設定を試すとき**：`python run.py prod --local` で起動し、http://localhost:8000/ を開きます。localhost でのアクセスを許可し、HTTPS 用の設定を切ります。インターネットに公開するときは使わないでください。
- **`400 Bad Request` / `DisallowedHost` が出たら**：アクセスしたドメインが `DJANGO_ALLOWED_HOSTS` に入っていません。起動時に「アクセスできるドメイン」が表示されるので確認してください。手元で `localhost` を開くなら `--local` を付けます。
- **HSTS**：最初は 1 時間（`DJANGO_HSTS_SECONDS=3600`）にしてあります。問題がなければ 1 年（`31536000`）に上げます。
- `python run.py check` で出る `security.W005` と `security.W021`（HSTS のサブドメインと preload）は、わざと無効にしているものです。

---

## 主な URL

| URL | 内容 | ログイン |
|---|---|---|
| `/` | トップページ | 不要 |
| `/stress/` `/depression/` `/anxiety/` | セルフチェック | 不要 |
| `/anxiety/result/` | 不安チェックの結果 | 不要 |
| `/takecare/` | セルフケア | 不要 |
| `/aichat/` | AI チャット（ブラウザ内で完結） | 不要 |
| `/signup/` `/login/` `/logout/` | 学生の登録・ログイン（メールアドレスで） | — |
| `/account/` | 自分の登録内容・パスワード変更 | 必要 |
| `/password-reset/` | パスワード再設定 | 不要 |
| `/soudan/` | 学生：相談の一覧と新規相談 | 必要 |
| `/soudan/thread/<匿名コード>/` | 学生：相談スレッド | 必要 |
| `/soudan/teacher/` | 教員：受信箱（「LINE連携」欄もここ） | 教員のみ |
| `/soudan/teacher/<匿名コード>/` | 教員：スレッドと返信 | 教員のみ |
| `/soudan/reveal/<匿名コード>/` | 管理者：緊急時の本人確認（理由の入力と記録が必須） | スタッフのみ |
| `/line/webhook` | LINE からの Webhook（POST のみ） | 不要（署名で確認） |
| `/admin/` | Django 管理画面 | スタッフのみ |

ログイン後は、教員なら受信箱へ、学生なら相談ページへ自動で移動します。

---

## 匿名相談のしくみ

```
学生 ──(匿名コードだけが見える)──▶ 教員
  │
  └─ 本名・連絡先・学籍番号は暗号化して保存する作り（StudentProfile）
       └─ 見られるのは管理者が /soudan/reveal/ で理由を書いたときだけ
          → 誰がいつ見たかを IdentityAccessLog に記録（このログは消せない）
```

- 学生 1 人と先生 1 人の組み合わせにつき、スレッドは 1 本です（`Conversation`）。
- 先生側の画面とメールには、学生の身元につながる情報を渡さないように作られています（`services.teacher_inbox_items` など）。
- **今は、本名・連絡先・学籍番号を入力する画面がありません。** 普通に登録した学生を本人確認の画面で照会しても、3 つとも「未登録」になります。登録時のメールアドレスは Django のユーザー（`/admin/` の「ユーザー」）にありますが、本人確認の画面には出ません。緊急時の対応に使う前に、どう確認するかを決めてください。
- 学生の連続送信は 10 分間に 8 通まで。通知メールは同じスレッドで 15 分に 1 通までです（`services.py` の先頭で変更できます）。

### 教員アカウントの作り方

教員は自分で登録できません（誰でも先生を名乗れてしまうため）。管理者が次の手順で作ります。

1. 教員を登録する。方法は次の 2 つ
   - `/admin/` の「先生・担当者」で 1 人ずつ登録する
   - 複数人をまとめて登録するときは、**リポジトリの外**に JSON ファイルを作り、`seed_teachers` で読み込む。
     教員の氏名・メールアドレスは個人情報なので、マイグレーションやリポジトリ内のファイルには書かない。

     ```bash
     # ~/peace-private/teachers.json（リポジトリの外に置く。中の場所を指定するとエラーになる）
     # [{"name": "氏名", "email": "address@example.ac.jp", "department": "学部・学科", "position": "教授", "degree": ""}]
     python manage.py seed_teachers ~/peace-private/teachers.json
     # .env に TEACHERS_SEED_FILE=~/peace-private/teachers.json と書けば、引数は省略できる
     ```

2. ログイン用アカウントを紐付ける

```bash
python manage.py link_teacher_login <教員のメールアドレス> <ユーザー名> [--password パスワード]
```

`--password` を省略すると、ランダムなパスワードが作られて表示されます。
同じメールアドレスのユーザーが既にいるときは、紐付けを止めます（ログインできなくなるのを防ぐため）。

### 本人確認（実名の照会）の権限

`/soudan/reveal/<匿名コード>/` を使えるのは、`is_staff` で、かつ「匿名相談の学生の本人情報を照会できる」（`mentalhealth.reveal_identity`）権限を持つユーザーだけです。`/admin/` の「ユーザー」画面で、担当のカウンセラーにだけこの権限を付けてください（superuser は最初から持っています）。

---

## データベースの表（`models.py`）

| モデル | 内容 |
|---|---|
| `Teacher` | 相談先の先生。`user` でログインアカウントと紐付く。LINE のユーザーIDと連携日時も持つ |
| `LineLinkCode` | LINE 連携用の 6 桁コード（10 分・1 回限り） |
| `LineLinkFailure` | 連携コードの間違いの記録。同じ LINE アカウントが 10 分間に 5 回間違えると、照合を一時的に止める |
| `StudentProfile` | 学生の本当の身元（本名・メール・学籍番号。暗号化するが、今は登録画面から入らない）と表示言語 |
| `Conversation` | 相談スレッド。匿名コード（`STU-xxxxxxxx`）を持つ |
| `Message` | スレッド内のメッセージ |
| `IdentityAccessLog` | 本人確認をした記録 |
| `PasswordResetToken` | パスワード再設定リンク（DB にはハッシュだけを保存。30 分・1 回限り） |
| `PasswordResetAttempt` | 再設定のリクエスト回数の制限用 |
| `LoginFailure` | ログイン失敗の記録。同じアカウントへの失敗 5 回、または同じ IP からの失敗 20 回で 15 分ロックする（`login_throttle.py`。`/admin/` も対象） |
| `StressTip`, `Consultation` | 管理画面には出るが、現在の画面からは使われていない古い表 |

---

## 設定（`peace/.env`）

| 名前 | 内容 |
|---|---|
| `MAIL_BACKEND` | メールの送り方。`ses`（既定）か `console`（開発専用。送信せずターミナルに表示） |
| `MAIL_FROM` | 送信元アドレス。SES で認証したものを使う（**必須**） |
| `MAIL_FROM_NAME` | 送信元として表示される名前（任意） |
| `SES_SMTP_HOST` / `SES_SMTP_PORT` | SES の SMTP エンドポイントとポート（**必須**。東京は `email-smtp.ap-northeast-1.amazonaws.com` と `587`） |
| `SES_SMTP_USER` / `SES_SMTP_PASSWORD` | SES で発行した SMTP 認証情報（**必須**） |
| `LINE_NOTIFY_ENABLED` | 先生への LINE 通知を使うか（既定 `true`） |
| `LINE_CHANNEL_ACCESS_TOKEN` / `LINE_CHANNEL_SECRET` / `LINE_BOT_BASIC_ID` | LINE の Messaging API の設定。空なら LINE が使えないだけで、アプリは動く |
| `LINE_TIMEOUT_SEC` | LINE の API を待つ秒数（既定 `5`） |
| `SITE_BASE_URL` | メールと LINE に載せるリンクの URL（初期値 `http://127.0.0.1:8000`） |
| `FIELD_ENCRYPTION_KEY` | 学生情報の暗号化キー。開発中は省略可（`field_encryption.key` を自動で作る）。**本番では必須** |
| `DJANGO_ENV` | `production` で本番設定。`run.py` が自動で設定するので、普段は書かなくてよい |
| `DJANGO_SECRET_KEY` | 本番の秘密鍵（本番では必須） |
| `DJANGO_ALLOWED_HOSTS` | 公開するドメイン。カンマ区切り（本番では必須。**開発中は空にする**） |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | `https://example.com` のようにスキーム付きで書く |
| `DJANGO_HTTPS` | 本番で HTTPS 用の設定を使うか（既定 `1`） |
| `DJANGO_HSTS_SECONDS` | HSTS の秒数（既定 `3600`） |
| `DJANGO_HSTS_INCLUDE_SUBDOMAINS` | HSTS をサブドメインにも広げるか（既定 `0`） |
| `PORT` | `run.py` で使うポート番号（既定 `8000`。`--port` が優先。`.env` ではなく OS の環境変数で指定する） |
| `WAITRESS_HOST` | 本番サーバーが待ち受けるアドレス（既定 `127.0.0.1`。普段は変えない） |
| `WAITRESS_TRUSTED_PROXY` | cloudflared が接続してくる IP（既定 `127.0.0.1`） |
| `TEACHERS_SEED_FILE` | `seed_teachers` で読み込む教員データの JSON（リポジトリの外に置く） |

---

## メール送信（Amazon SES）

通知メールとパスワード再設定メールは、Amazon SES の SMTP インターフェースで送ります。設定はすべて `.env` に書きます。

### 開発中にメールの本文を見る

`.env` に次のように書いて `python run.py dev` で起動すると、メールは送信されず、パスワード再設定のリンクなどを含む本文がターミナルに表示されます。SES の設定（`MAIL_FROM` と `SES_SMTP_*`）はなくてもかまいません。

```bash
MAIL_BACKEND=console
```

- 起動時に「メールは送信されず、ターミナルに表示されます」という警告が出ます。
- **開発専用です。** `python run.py prod`（`--local` も含む）など `DEBUG=False` になる起動では、エラーで止まります。
- `MAIL_BACKEND` を書かないときは `ses` です。`ses` と `console` 以外の値ではエラーで止まります。

### AWS 側で必要な準備

AWS のコンソールで、管理者が行います。リージョンは東京（`ap-northeast-1`）の例です。

1. **送信元を認証する**：`MAIL_FROM` に使うドメイン（またはアドレス）を SES で認証する。届きやすくするため、ドメインに DKIM・SPF・DMARC を設定するのが望ましい。
2. **SMTP 認証情報を発行する**：SES のコンソールの「SMTP 認証情報」で、ユーザー名とパスワードを作る。**IAM のアクセスキーとは別物**で、アクセスキーを `.env` に書いても送れない。
3. **本番アクセスを申請する**：作ったばかりの SES は「サンドボックス」状態で、認証済みのアドレス（またはドメイン）にしか送れず、1 日の送信数にも上限がある。学生や教員に送る前に、本番アクセスを申請する。

### `.env` の書き方

```bash
MAIL_FROM=no-reply@example.com        # SES で認証した送信元
MAIL_FROM_NAME="Peace Mind"           # 任意
SES_SMTP_HOST=email-smtp.ap-northeast-1.amazonaws.com   # 認証したリージョンに合わせる
SES_SMTP_PORT=587
SES_SMTP_USER=...                     # 手順 2 のユーザー名
SES_SMTP_PASSWORD='...'               # 手順 2 のパスワード
```

### テスト送信

```bash
cd peace-mind/peace
python manage.py send_test_mail <宛先のメールアドレス>
```

1 通だけ送ります。サンドボックス中は、宛先も SES で認証済みのアドレスにしてください。失敗したときは、SES のエラーが表示されます。

| エラー | 主な原因 |
|---|---|
| `SMTPAuthenticationError: (535, ...)` | `SES_SMTP_USER` / `SES_SMTP_PASSWORD` が違う。別のリージョンの認証情報か、IAM のアクセスキーを書いている |
| `554 ... Email address is not verified` | 送信元が認証されていない。またはサンドボックス中に、認証していない宛先へ送った |
| `454 Throttling failure` | 送信数の上限に達した |

ログとエラー表示では、宛先などのメールアドレスを `[アドレス]` に置き換えています（匿名相談の学生のアドレスをログに残さないため）。

---

## LINE 通知

学生から相談が届くと、先生へのメールに加えて、**連携済みの先生の LINE** にも知らせます。

- 送るのは定型文と受信箱のリンクだけです。相談内容・学生の情報・匿名コードは送りません。
- 送る相手とタイミングはメール通知と同じです（同じスレッドで 15 分に 1 通まで）。
- LINE への送信に失敗しても、相談の受付とメール通知には影響しません。失敗はログに残ります。

### 導入手順

1. **チャネルを作る**：[LINE Official Account Manager](https://manager.line.biz/) で公式アカウントを作り、Messaging API を有効にする。[LINE Developers](https://developers.line.biz/console/) に、そのチャネルが表示される。
2. **ライブラリと DB を更新する**：

   ```bash
   cd peace-mind/peace
   pip install -r requirements.txt
   python manage.py migrate            # run.py で起動する場合は自動で実行される
   ```

3. **`.env` に設定を書く**（LINE Developers の画面からコピーする）：

   ```bash
   LINE_NOTIFY_ENABLED=true
   LINE_CHANNEL_ACCESS_TOKEN=...       # Messaging API設定 → チャネルアクセストークン（長期）
   LINE_CHANNEL_SECRET=...             # チャネル基本設定 → チャネルシークレット
   LINE_BOT_BASIC_ID=@...              # Messaging API設定 → ボットのベーシックID
   SITE_BASE_URL=https://example.com   # 公開URL。通知のリンクに使う
   ```

   サーバーを再起動して、`python tools/send_test.py --check` で確認する。
4. **Webhook URL を登録する**：LINE Developers の「Messaging API設定」で、Webhook URL に `https://<公開ドメイン>/line/webhook` を書き、「Webhookの利用」をオンにする。最後に `/` は付けない。LINE からは HTTPS でしか届かないので、Cloudflare Tunnel で公開した URL を使う。「検証」を押して成功すれば OK。
   - Cloudflare Access などのログイン画面や、ボット対策の確認画面をかけている場合は、`/line/webhook` だけ対象から外す。
5. **自動応答を止める**：LINE Official Account Manager の「応答設定」で、**応答メッセージ**と**あいさつメッセージ**をオフにする。オンのままだと、連携の返信と重なって届く。
6. **先生が連携する**：先生がログインし、受信箱の「LINE連携」で「連携する」を押す。QR コードをスマートフォンで読み取り、友だち追加をして、入力済みのコードを送信する。画面が「連携済み」に変われば完了。
7. **テスト送信をする**：

   ```bash
   python tools/send_test.py --teacher <先生のIDかメールアドレス> --url https://<公開ドメイン>/soudan/teacher/
   ```

### 連携の解除

受信箱の「連携を解除」を押すか、LINE で公式アカウントをブロックすると、連携が消えて LINE には届かなくなります。ブロックを解除しただけでは元に戻らないので、もう一度連携してください。

---

## コミット前の自動チェック（pre-commit）

DB（`db.sqlite3`）・`.env`・鍵・バックアップのファイルや、パスワード・APIキーなどの文字列を、うっかりコミットしないための仕組みです。
設定はリポジトリ直下の `.pre-commit-config.yaml` にあります。**クローンしたら、各自のPCで最初に 1 回だけ**次を実行してください。

```bash
cd peace-mind                     # リポジトリ直下（.pre-commit-config.yaml がある場所）
pip install pre-commit            # 仮想環境の中でも、pipx install pre-commit でもよい
pre-commit install                # git commit のたびに自動でチェックが動くようになる
pre-commit run --all-files        # （任意）今あるファイルを一度まとめてチェックする
```

- 初回のコミットのときに gitleaks が自動でダウンロード・ビルドされます（数分かかることがあります。Go がなければ pre-commit が用意します）。
- チェックの内容
  - **gitleaks**：パスワード・APIキー・秘密鍵などの文字列を検出する
  - **forbid-sensitive-files**：`*.sqlite3`、`*.sqlite3-journal`、`*.bak`、`*.dump`、`*.key`、`*.pem`、`.env`、`media/` のファイルそのものを止める（gitleaks はバイナリの DB ファイルを検出できないため）
- 止められたら、`git restore --staged <ファイル>` でステージから外してください。`--no-verify` でチェックを飛ばさないでください。
- これらのファイルは `.gitignore` にも入っているので、普通の `git add` ではそもそもステージされません（`git add -f` で無理に追加したときの最後の砦です）。

---

## 翻訳

- 翻訳する文は、テンプレートでは `{% translate %}`、Python では `_()`、JS では `gettext()` で書きます。
- 翻訳ファイルは `mentalhealth/locale/<言語>/LC_MESSAGES/django.po`（JS 用は `djangojs.po`）です。今あるのは英語だけで、ほかの言語を選ぶと日本語で表示されます。
- `.po` を直したら、次のコマンドで `.mo` を作り直してからサーバーを再起動します。GNU gettext がなくても動きます。

```bash
python manage.py compile_translations
```

---

## テスト

```bash
cd peace-mind/peace
python manage.py test mentalhealth
```

パスワード再設定・ページ表示・登録・匿名相談のプライバシー・メール送信・LINE 通知と連携などを確認します。

---

## 注意

- **仮想環境は Git に入れません。** 各自のパソコンで `python -m venv .venv` を実行して作ってください（`.gitignore` で `venv/` と `.venv/` を除外しています）。
- **使っていないファイルは `old/` にあります。** 一覧と理由は `old/README.md` を見てください。
- データベースは SQLite です。利用者が少ないうちは問題ありませんが、同時に書き込む人が増えたら PostgreSQL などへの移行を考えてください。
