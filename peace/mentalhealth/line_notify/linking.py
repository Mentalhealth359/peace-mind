"""先生と LINE アカウントの連携：コードの発行・照合・解除と、照合失敗の回数制限。"""
import secrets
from datetime import timedelta
from enum import Enum, auto
from urllib.parse import quote

import segno
from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from ..models import LineLinkCode, LineLinkFailure, Teacher
from ..password_reset import hash_email
from .config import is_linking_available

CODE_DIGITS = 6
CODE_TTL = timedelta(minutes=10)
CODE_ISSUE_ATTEMPTS = 10

FAILURE_WINDOW = timedelta(minutes=10)
FAILURE_LIMIT = 5

QR_SCALE = 5


class LinkStatus(Enum):
    LINKED = auto()
    INVALID_CODE = auto()
    LINKED_TO_ANOTHER_TEACHER = auto()
    TOO_MANY_FAILURES = auto()


def issue_code(teacher: Teacher) -> LineLinkCode:
    """新しいコードを発行する。同じ先生の、まだ使っていないコードは無効にする。"""
    now = timezone.now()
    with transaction.atomic():
        # 期限切れのコードも一緒に片付け、同じ数字をまた使えるようにする（未使用の code はユニーク）
        LineLinkCode.objects.filter(used_at__isnull=True).filter(
            Q(teacher=teacher) | Q(expires_at__lte=now)
        ).update(used_at=now)
        for _attempt in range(CODE_ISSUE_ATTEMPTS):
            code = f"{secrets.randbelow(10 ** CODE_DIGITS):0{CODE_DIGITS}d}"
            try:
                with transaction.atomic():
                    return LineLinkCode.objects.create(teacher=teacher, code=code, expires_at=now + CODE_TTL)
            except IntegrityError:
                continue  # ほかの先生が使っている最中の数字と重なった
    raise RuntimeError("連携コードを発行できませんでした（使われていない数字が見つかりません）")


def get_active_code(teacher: Teacher) -> LineLinkCode | None:
    return _active_codes().filter(teacher=teacher).order_by('-created_at').first()


def _active_codes():
    return LineLinkCode.objects.filter(used_at__isnull=True, expires_at__gt=timezone.now())


def link_by_code(line_user_id: str, code: str) -> tuple[LinkStatus, Teacher | None]:
    """コードを照合し、合っていれば連携する。連携できたときだけ先生も返す。"""
    if _is_locked(line_user_id):
        return LinkStatus.TOO_MANY_FAILURES, None

    link_code = _active_codes().select_related('teacher').filter(code=code).first()
    if link_code is None:
        _record_failure(line_user_id)
        return LinkStatus.INVALID_CODE, None
    teacher = link_code.teacher
    if Teacher.objects.filter(line_user_id=line_user_id).exclude(pk=teacher.pk).exists():
        return LinkStatus.LINKED_TO_ANOTHER_TEACHER, None

    now = timezone.now()
    try:
        with transaction.atomic():
            # 条件付き UPDATE で使用済みにするので、同じコードが同時に届いても成功するのは1回だけ
            if not _active_codes().filter(pk=link_code.pk).update(used_at=now):
                return LinkStatus.INVALID_CODE, None
            Teacher.objects.filter(pk=teacher.pk).update(line_user_id=line_user_id, line_linked_at=now)
    except IntegrityError:
        # 確認した直後に、同じ LINE アカウントが別の先生と連携された
        return LinkStatus.LINKED_TO_ANOTHER_TEACHER, None
    LineLinkFailure.objects.filter(line_user_hash=hash_email(line_user_id)).delete()
    return LinkStatus.LINKED, teacher


def unlink_teacher(teacher: Teacher) -> None:
    """先生の画面からの解除。"""
    Teacher.objects.filter(pk=teacher.pk).update(line_user_id=None, line_linked_at=None)


def unlink_line_user(line_user_id: str) -> None:
    """ブロック・友だち解除による解除。"""
    Teacher.objects.filter(line_user_id=line_user_id).update(line_user_id=None, line_linked_at=None)


def _is_locked(line_user_id: str) -> bool:
    return LineLinkFailure.objects.filter(
        line_user_hash=hash_email(line_user_id), created_at__gt=timezone.now() - FAILURE_WINDOW,
    ).count() >= FAILURE_LIMIT


def _record_failure(line_user_id: str) -> None:
    LineLinkFailure.objects.filter(created_at__lte=timezone.now() - FAILURE_WINDOW).delete()
    LineLinkFailure.objects.create(line_user_hash=hash_email(line_user_id))


def talk_url(code: str) -> str:
    """コードが入力された状態で、公式アカウントとのトークを開く URL。"""
    basic_id = '@' + settings.LINE_BOT_BASIC_ID.lstrip('@')
    return f"https://line.me/R/oaMessage/{quote(basic_id, safe='@')}/?{quote(code, safe='')}"


def panel_data(teacher: Teacher) -> dict:
    """先生画面の「LINE連携」欄に渡すデータ。LINE のユーザーIDは渡さない。"""
    if teacher.line_user_id:
        return {
            'state': 'linked',
            'linked_at': teacher.line_linked_at,
            'is_paused': not settings.LINE_NOTIFY_ENABLED,
        }
    if not is_linking_available():
        return {'state': 'unavailable'}
    link_code = get_active_code(teacher)
    if link_code is None:
        return {'state': 'unlinked'}
    url = talk_url(link_code.code)
    return {
        'state': 'pending',
        'code': link_code.code,
        'expires_at': link_code.expires_at,
        'talk_url': url,
        'qr_svg': segno.make(url, micro=False).svg_inline(scale=QR_SCALE),
    }
