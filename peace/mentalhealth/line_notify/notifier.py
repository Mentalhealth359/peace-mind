"""相談が届いたことを先生の LINE に知らせる。失敗しても、相談の受付とメール通知には影響させない。"""
import logging
import threading
from collections.abc import Iterable

from ..models import Teacher
from .client import describe_error, push_text
from .config import notify_blocked_reason
from .messages import NEW_CONSULTATION

logger = logging.getLogger(__name__)


def notify_new_consultation(teachers: Iterable[Teacher], url: str) -> threading.Thread | None:
    """
    連携済みの先生にだけ、定型文と url を別スレッドで送る。例外は出さない。
    戻り値は送信中のスレッド（送る相手がいないときや送れないときは None）。
    """
    try:
        reason = notify_blocked_reason()
        if reason:
            logger.info("LINE 通知は送りません: %s", reason)
            return None
        # 別スレッドで DB に触らずに済むよう、必要な値だけを取り出しておく
        targets = [(teacher.pk, teacher.line_user_id) for teacher in teachers if teacher.line_user_id]
        if not targets:
            return None
        thread = threading.Thread(target=_send_to_all, args=(targets, url), daemon=True)
        thread.start()
        return thread
    except Exception as error:
        logger.warning("LINE 通知を始められませんでした: %s", describe_error(error))
        return None


def _send_to_all(targets: list[tuple[int, str]], url: str) -> None:
    text = NEW_CONSULTATION.format(url=url)
    for teacher_id, line_user_id in targets:
        try:
            push_text(line_user_id, text)
        except Exception as error:
            # 1人の失敗で、ほかの先生への送信を止めない
            logger.warning("LINE 通知に失敗しました (teacher_id=%s): %s", teacher_id, describe_error(error))
