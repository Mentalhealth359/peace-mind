# AIチャットのモデル・ライブラリーの更新手順

AIチャットは、モデルもライブラリーもバージョンを固定しています。外部で新しい版が出ても、ここの手順で変えるまで動きは変わりません。

設定はすべて `peace/mentalhealth/static/mentalhealth/aichat/models.js` にあります。標準の段階は、画面の言語ごとに別のモデル（`byLanguage` の `ja` と `en`）を使います。
AIへの指示（システムプロンプト）は、同じフォルダーの `system-prompt.js` に日本語版と英語版があります。相談先の番号は `peace/mentalhealth/help_contacts.json` だけに書き、画面と指示の両方がそこから読みます。受付時間は `_yorisoi_note.html` と `system-prompt.js` にあります。どちらも公式サイトで定期的に確かめてください。

## モデルを更新する

1. 新しいコミットのハッシュを調べる。

   ```bash
   curl -s https://huggingface.co/api/models/LiquidAI/LFM2.5-1.2B-JP-ONNX | python3 -c "import json,sys; print(json.load(sys.stdin)['sha'])"
   ```

2. `models.js` の `revision` を書き換える（40文字のハッシュ。`main` は使わない）。
3. 別のモデルに変えるときは、次も確かめて直す。
   - `weightsFile` と `downloadBytes`：Hugging Face の Files タブで、q4 の重みと `tokenizer.json` の大きさを見る
   - `minGpuBufferBytes`：いちばん大きい重み1つの大きさ以上にする
   - `stopToken`：チャットテンプレートで発言の終わりに付く記号
   - `generation`：モデルカードの推奨値。`min_p` と `presence_penalty` は Transformers.js が対応していない
4. 下の「確認」をしてからコミットする。

## Transformers.js を更新する

次の4つを、必ず同時に変えます。

1. `models.js` の `scriptUrl`
2. `models.js` の `scriptIntegrity`

   ```bash
   curl -sL <scriptUrl> | openssl dgst -sha384 -binary | openssl base64 -A
   ```

3. `peace/mentalhealth/views.py` の `TRANSFORMERS_SCRIPT_URL`
4. `peace/tools/fetch_wasm.py` の `ONNXRUNTIME_VERSION` と `FILES`（sha256）。新しい Transformers.js が使う onnxruntime-web と同じ版にする

   ```bash
   # 使う版を調べる
   curl -s https://registry.npmjs.org/@huggingface/transformers/<版> | python3 -c "import json,sys; print(json.load(sys.stdin)['dependencies']['onnxruntime-web'])"
   # 4つのファイルの sha256 を調べる
   for f in ort-wasm-simd-threaded{,.asyncify}.{mjs,wasm}; do echo "$f $(curl -sfL https://cdn.jsdelivr.net/npm/onnxruntime-web@<版>/dist/$f | sha256sum)"; done
   # 取ってきて置く
   cd peace && python tools/fetch_wasm.py
   ```

   `.mjs` は Git に入っているので、変わったらコミットする。

`worker.js` は、URL のひな形（`remotePathTemplate`）にハッシュを直接入れています。4.3.2 がトークナイザーの確認のときだけ `main` を見に行くためです。

## WASM を置く（クローンしたあと・デプロイのとき）

`.wasm`（2つで約40MB）は Git に入れていません。クローンしたあとと、デプロイのたびに、`run.py prod` の前に実行します。

```bash
cd peace
python tools/fetch_wasm.py
```

- そろっていれば、確認だけして終わります。
- sha256 が合わないときは、何も置かずにエラーで止まります。そのまま公開せず、版とハッシュを確かめてください。
- 実行しないまま本番で起動すると、`collectstatic` は成功しますが、AIチャットのページだけが 500 エラーになります。

## 確認

```bash
cd peace
node --test mentalhealth/js_tests/*.test.mjs   # Node.js 22.7 以上
python manage.py test mentalhealth
```

そのあと AIチャットを開き、次を見ます。

- 日本語と英語で1往復ずつ会話でき、同じ文が続かない
- 開発者ツールの Network で、`huggingface.co` の URL に新しいハッシュが入っている（`/resolve/main/` がない）
- `ort-wasm-…` が自分のサイトから読み込まれている
- 初めて開いたときは「始める」ボタンが出て、押すまで `huggingface.co` への通信がない

## 古いキャッシュを消す

モデルは、ブラウザの Cache Storage の `transformers-cache` に、ハッシュ入りの URL ごとに保存されます。`revision` を変えると新しいファイルが使われますが、**古いファイル（1つ約0.6〜1.2GB）は自動では消えません**。

- **開発者**：AIチャットのページで開発者ツールの Console を開いて実行する。今のハッシュ以外を消す。

  ```js
  const keep = ["<軽量の revision>", "<標準・日本語の revision>", "<標準・英語の revision>"];
  const cache = await caches.open("transformers-cache");
  for (const request of await cache.keys()) {
    if (!keep.some((hash) => request.url.includes(hash))) await cache.delete(request);
  }
  ```

- **利用者**：ブラウザの設定から、このサイトのデータを削除する（ログインも解除される）。
- **WebLLM を使っていたころのモデル**：IndexedDB の `webllm/` で始まるデータベースに残っている。開発者ツールの Application → IndexedDB から消せる。上の「サイトのデータを削除」でも消える。
