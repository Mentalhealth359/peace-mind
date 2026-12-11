"""LINE から届く Webhook の処理。連携コードの照合以外のメッセージには反応しない。"""
import logging
import re
import unicodedata

from django.conf import settings
from linebot.v3.webhook import SignatureValidator, WebhookParser
from linebot.v3.webhooks import (
    Event,
    FollowEvent,
    MessageEvent,
    TextMessageContent,
    UnfollowEvent,
    UserSource,
)

from . import messages
from .client import describe_error, reply_text
from .linking import FAILURE_WINDOW, LinkStatus, link_by_code, unlink_line_user

logger = logging.getLogger(__name__)

CODE_PATTERN = re.compile(r'[0-9]{6}')


def is_valid_signature(body: bytes, signature: str) -> bool:
    if not settings.LINE_CHANNEL_SECRET:
        # 空の鍵で作った署名は誰でも偽造できるので、設定がないときは必ず拒否する
        logger.warning("LINE_CHANNEL_SECRET が設定されていないため、Webhook を拒否しました")
        return False
    try:
        text = body.decode('utf-8')
    except UnicodeDecodeError:
        return False
    return SignatureValidator(settings.LINE_CHANNEL_SECRET).validate(text, signature)


def handle_webhook(body: bytes, signature: str) -> None:
    """署名を確認済みの Webhook を処理する。例外は出さずにログに残す（LINE には常に 200 を返すため）。"""
    try:
        events = WebhookParser(settings.LINE_CHANNEL_SECRET).parse(body.decode('utf-8'), signature)
    except Exception as error:
        logger.error("LINE の Webhook を読み取れませんでした: %s", describe_error(error))
        return
    for event in events:
        try:
            _handle_event(event)
        except Exception:
            logger.exception("LINE の Webhook の処理に失敗しました (event=%s)", type(event).__name__)


def _handle_event(event: Event) -> None:
    # グループなどでは返信がほかの人にも見えるので、1対1のトークだけを扱う
    if not isinstance(event.source, UserSource) or not event.source.user_id:
        return
    line_user_id = event.source.user_id
    if isinstance(event, UnfollowEvent):
        unlink_line_user(line_user_id)
    elif isinstance(event, FollowEvent):
        _reply(event.reply_token, messages.HOW_TO_LINK)
    elif isinstance(event, MessageEvent) and isinstance(event.message, TextMessageContent):
        # 日本語入力のまま打った全角の数字も受け付ける
        code = unicodedata.normalize('NFKC', event.message.text).strip()
        if CODE_PATTERN.fullmatch(code):
            _reply(event.reply_token, _link_and_describe(line_user_id, code))


def _link_and_describe(line_user_id: str, code: str) -> str:
    status, teacher = link_by_code(line_user_id, code)
    if status is LinkStatus.LINKED:
        return messages.LINKED.format(name=teacher.name)
    if status is LinkStatus.LINKED_TO_ANOTHER_TEACHER:
        return messages.LINKED_TO_ANOTHER_TEACHER
    if status is LinkStatus.TOO_MANY_FAILURES:
        return messages.TOO_MANY_FAILURES.format(minutes=int(FAILURE_WINDOW.total_seconds() // 60))
    return messages.INVALID_CODE


def _reply(reply_token: str | None, text: str) -> None:
    """返信に失敗しても、連携の結果は変えない。"""
    if not reply_token:
        return
    try:
        reply_text(reply_token, text)
    except Exception as error:
        logger.warning("LINE の返信に失敗しました: %s", describe_error(error))
