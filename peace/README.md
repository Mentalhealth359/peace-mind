# Peace Mind（Django プロジェクト）

学生向けのメンタルヘルス支援 Web アプリです。ここには、起動方法と、使っている技術・情報をまとめています。
本番での公開、メールと LINE の設定、教員アカウントの作り方などは、[リポジトリ直下の README](../README.md) を見てください。

---

## 動かし方

Python 3.11 以上で動きます（3.12 でテスト済み）。

```bash
cd peace-mind/peace              # この README があるフォルダ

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
- `.env` に必須のメール設定がないと、足りない変数名を表示して起動を止めます。`.env.example` のダミー値のままなら起動できますが、メールは送られず、失敗したことがターミナルのログに出ます。SES なしでメールの本文を見たいときは、「[開発中にメールの本文を見る](../README.md#開発中にメールの本文を見る)」を参照してください。

### よく使うコマンド

| コマンド | 内容 |
|---|---|
| `python run.py dev` | 開発サーバーを起動する（`--port 8001` でポートを変えられる） |
| `python run.py prod --local` | 本番設定を自分の PC で試す（先に `.env` に本番用の鍵などが必要） |
| `python run.py check` | 本番設定に問題がないか確認する |
| `python manage.py test mentalhealth` | 自動テストを実行する |
| `node --test mentalhealth/js_tests/*.test.mjs` | AI チャットのモデル選びなどのテストを実行する（Node.js 22.7 以上） |
| `python tools/fetch_wasm.py` | AI チャットの WASM を取ってきて、ハッシュを確かめて置く |
| `python manage.py compile_translations` | 翻訳ファイル（`.po`）を直したあとに変換する |

---

## 使っている技術と情報

### 技術

| 種類 | 使っているもの |
|---|---|
| 言語・フレームワーク | Python 3.11 以上、Django 5.2.17 |
| データベース | SQLite（`db.sqlite3`） |
| 画面 | Django テンプレート、CSS（`calm.css` の 1 ファイル）、JavaScript。ビルドは不要 |
| 暗号化 | cryptography（Fernet） |
| LINE・QR コード | line-bot-sdk 3 系、segno |
| 設定の読み込み | python-dotenv |
| 本番サーバー・静的ファイル | waitress、WhiteNoise |
| AI チャット | Transformers.js 4.3.2。モデルは端末に合わせて自動で選ぶ（標準：日本語表示は LFM2.5-1.2B-JP・英語表示は LFM2.5-1.2B-Instruct、軽量：Qwen3.5-0.8B）。WebGPU がなくても CPU で動く。更新手順は [docs/aichat-model-update.md](../docs/aichat-model-update.md) |

Python ライブラリの正確な指定は `requirements.txt` にあります。

### 外部サービス

| サービス | 使う場面 | 送られるもの |
|---|---|---|
| Google Fonts（Zen Maru Gothic、Material Symbols など） | 全ページ | 利用者のブラウザからのアクセス（IP アドレスなど） |
| jsDelivr / Hugging Face | AI チャットを開いたとき（Transformers.js とモデルのダウンロード。初回は約0.6〜1.2GB） | 同上。会話の内容は送らない |
| Amazon SES | 通知メール、パスワード再設定メール | 宛先のメールアドレスと、定型文・リンク。相談内容は載せない |
| LINE Messaging API（任意） | 連携済みの先生への通知 | 先生の LINE ユーザーID と、定型文・受信箱のリンク |
| Cloudflare Tunnel | 本番での公開 | サイトへの通信全体 |

### 保存する情報

| 情報 | 保存場所 | 暗号化 |
|---|---|---|
| ユーザー名・メールアドレス | DB（Django のユーザー） | なし |
| パスワード | DB（Django のユーザー） | ハッシュだけを保存 |
| 学生の氏名・連絡用メールアドレス・学籍番号 | DB（`StudentProfile`） | あり。**ただし今は入力する画面がなく、登録した学生の分は空のまま**（開発用のダミーデータにだけ入る） |
| 相談のメッセージ | DB（`Message`） | なし。管理画面で閲覧権限のあるスタッフも読める |
| 先生の氏名・所属・メールアドレス・LINE ユーザーID | DB（`Teacher`） | なし |
| ログイン失敗・再設定リクエストの記録 | DB | メールアドレスは鍵付きハッシュ。IP アドレスはそのまま |
| 本人確認をした記録 | DB（`IdentityAccessLog`） | なし |
| ログイン状態・選んだ言語 | クッキー（ログイン状態は DB にも） | — |

保存しない情報：

- **セルフチェックの回答**：ブラウザの中で採点し、サーバーには送りません。ただし不安チェックは、合計点を結果ページの URL（`/anxiety/result/?score=…`）に付けるので、点数がアクセスログやブラウザの履歴に残ることがあります。
- **選んだ気持ち（トップページ）**：送信も保存もしません。
- **AI チャットの会話**：ブラウザのメモリの中だけで扱い、5 分間操作がないときやページを離れたときに消えます。AI のモデルはブラウザにキャッシュされます。

### 質問票とアイコン

- 気分の落ち込みのチェックは PHQ-9、不安のチェックは GAD-7 の形式です。質問文は公式の翻訳版ではないので、正式に運用するときは[公式版](https://www.phqscreeners.com/)への置き換えを検討してください（`mentalhealth/questionnaires.py`）。
- ストレスチェックは 30 問です。質問の出典は、コードには書かれていません。
- アイコンと favicon は Google の Material Symbols（Apache License 2.0）です。
- 結果は簡易的な目安で、診断ではありません。
