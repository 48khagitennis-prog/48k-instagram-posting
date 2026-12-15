# 48K SNS 予約投稿（自前の仕組み）

Instagram の API には予約投稿の機能がないため、GitHub Actions を 15 分ごとに動かして「期限の来た投稿を 1 本だけ公開する」仕組みにしています。Mac が止まっていても動きます。

## 中身
- `queue.json`：投稿の順番と予定時刻（1 日 10 本、8:00〜21:00）
  - `"hold": "base"` の投稿は出しません。BASE にまだ載っていない LUZZ 新商品と、それを含むまとめ投稿です。
- `posts/<id>/`：投稿画像（JPEG）と `caption.txt`
- `state.json`：投稿済みの記録。二重投稿を防ぐため、Actions が自動で更新します。
- `scripts/build_queue.py`：手元で実行し、`thumbs/out` から posts と queue を作り直します。
- `scripts/publish_instagram.py`：Actions が実行する本体です。
  - 既定は dry-run です。リポジトリ変数 `IG_LIVE=1` のときだけ送信します。
- `.github/workflows/refresh-token.yml`：Instagram のトークン（60 日で失効）を週 1 回延長します。

## 安全装置
- 1 回の実行で 1 本まで。前回の投稿から 50 分は空けます。
- 公開の直前に `publishing` と記録します。結果が分からないときは再送しません。
  - 次の実行で、最近の投稿のキャプションと照合します。
  - 見つからなければ `needs_review` にして、人が確認するまで止めます。
- テスト：`python3 -I tests/test_publish.py`

## 準備（本人が行う）
1. Instagram をプロアカウント（ビジネス）にします。Facebook ページとの連携は不要です（Instagram ログイン方式）。
2. Meta for Developers でアプリを作ります。
   - 「Instagram API（Instagram ログイン）」を追加し、`instagram_business_basic` と `instagram_business_content_publish` を有効にします。
   - 店のアカウントでトークンを発行します。
3. GitHub に公開リポジトリを作り、このフォルダを push します。
   - 画像は Meta のサーバーが公開 URL から取りに来るため、公開リポジトリにする必要があります。
   - 中身は商品画像とキャプションだけで、秘密情報は入りません。
4. リポジトリの Settings → Secrets に `IG_TOKEN`、`IG_USER_ID`、`GH_SECRET_PAT` を登録します。
   - `GH_SECRET_PAT` は、このリポジトリの Secrets を書ける fine-grained トークンです。
5. Variables に `IG_LIVE=0` を入れて、Actions を手動で 1 回実行し、dry-run のログを確認します。
6. 確認できたら `IG_LIVE=1` にします。

## YouTube
YouTube の API は予約公開（`publishAt`）に対応しています。

- 毎週、手元の Mac で動画を作ります（`../automation/video`）。
- `../automation/youtube/upload_youtube.py` で「非公開＋公開予定日時つき」でアップロードします。
- アップロードしておけば、公開は YouTube 側で行われます。
- 常時動くクラウドの仕組みは要りません。
