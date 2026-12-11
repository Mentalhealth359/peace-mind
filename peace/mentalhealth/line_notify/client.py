"""LINE Messaging API（line-bot-sdk v3）の呼び出し。"""
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

from django.conf import settings
from linebot.v3.messaging import (
    ApiClient,
    ApiException,
    Configuration,
    MessagingApi,
    PushMessageRequest,
    ReplyMessageRequest,
    TextMessage,
)

ERROR_BODY_LIMIT = 200


@contextmanager
def _messaging_api() -> Iterator[MessagingApi]:
    configuration = Configuration(
        host=settings.LINE_API_HOST,
        access_token=settings.LINE_CHANNEL_ACCESS_TOKEN,
    )
    # 既定では接続エラーを3回まで再試行し、LINE_TIMEOUT_SEC の何倍も待つことがあるので止める
    configuration.retries = False
    with ApiClient(configuration) as api_client:
        yield MessagingApi(api_client)


def push_text(line_user_id: str, text: str) -> None:
    """1人に送る。失敗したときは SDK や通信の例外をそのまま出す。"""
    with _messaging_api() as api:
        api.push_message(
            PushMessageRequest(to=line_user_id, messages=[TextMessage(text=text)]),
            x_line_retry_key=str(uuid.uuid4()),
            _request_timeout=settings.LINE_TIMEOUT_SEC,
        )


def reply_text(reply_token: str, text: str) -> None:
    with _messaging_api() as api:
        api.reply_message(
            ReplyMessageRequest(reply_token=reply_token, messages=[TextMessage(text=text)]),
            _request_timeout=settings.LINE_TIMEOUT_SEC,
        )


def describe_error(error: Exception) -> str:
    """
    ログに出してよい形のエラー説明を作る。
    通信の例外の文字列には、トークンやユーザーIDが入ることがあるので、種類の名前だけを使う。
    """
    if isinstance(error, ApiException):
        body = str(error.body or '')[:ERROR_BODY_LIMIT]
        return f"HTTP {error.status} {error.reason} {body}".strip()
    return type(error).__name__
