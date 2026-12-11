"""
先生への LINE 通知と、先生の LINE アカウントの連携。

  config.py    .env の設定がそろっているかの確認
  messages.py  LINE に送る文面（相談内容・学生の情報は入れない）
  client.py    Messaging API の呼び出し
  notifier.py  相談が届いたときの通知（別スレッドで送る）
  linking.py   連携コードの発行・照合・解除
  webhook.py   LINE から届くイベントの処理
"""
