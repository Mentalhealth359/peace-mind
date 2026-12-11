"""LINE 連携の画面操作（ログイン中の先生本人だけ）と、LINE からの Webhook の入口。"""
from django.contrib.auth.decorators import login_required
from django.http import (
    Http404,
    HttpRequest,
    HttpResponse,
    HttpResponseBadRequest,
    JsonResponse,
)
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from .line_notify.config import is_linking_available
from .line_notify.linking import get_active_code, issue_code, unlink_teacher
from .line_notify.webhook import handle_webhook, is_valid_signature
from .models import Teacher


def _own_teacher(request: HttpRequest) -> Teacher:
    """操作の対象は、常にログイン中の先生本人（リクエストから先生を指定させない）。"""
    if not hasattr(request.user, 'teacher_profile'):
        raise Http404("このページは教員アカウント専用です。")
    return request.user.teacher_profile


def _back_to_panel() -> HttpResponse:
    return redirect(reverse('mentalhealth:teacher_inbox') + '#line-link')


@login_required
@require_POST
def line_issue_code_view(request: HttpRequest) -> HttpResponse:
    teacher = _own_teacher(request)
    if is_linking_available() and not teacher.line_user_id:
        issue_code(teacher)
    return _back_to_panel()


@login_required
@require_POST
def line_unlink_view(request: HttpRequest) -> HttpResponse:
    unlink_teacher(_own_teacher(request))
    return _back_to_panel()


@never_cache
@login_required
@require_GET
def line_status_view(request: HttpRequest) -> JsonResponse:
    """連携が終わったかを、画面から数秒ごとに確認するためのもの。"""
    teacher = _own_teacher(request)
    return JsonResponse({
        'linked': bool(teacher.line_user_id),
        'code_active': get_active_code(teacher) is not None,
    })


# LINE のサーバーから届くので CSRF トークンは付かない。代わりに署名で送信元を確かめる。
@csrf_exempt
@require_POST
def line_webhook_view(request: HttpRequest) -> HttpResponse:
    signature = request.headers.get('X-Line-Signature', '')
    if not is_valid_signature(request.body, signature):
        return HttpResponseBadRequest('invalid signature')
    handle_webhook(request.body, signature)
    return HttpResponse('OK')
