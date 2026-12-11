"""
ログインの総当たり対策（失敗回数による一時ロック）。

- 同じログインID（メールアドレス／ユーザー名）への失敗が LOGIN_FAILURE_LIMIT_PER_ACCOUNT 回、
  または同じIPからの失敗が LOGIN_FAILURE_LIMIT_PER_IP 回を超えたら、LOGIN_LOCK_WINDOW の間ログインさせない
- ロック中はパスワードを照合しない（ロック中に正しいパスワードを当てても、当たったことがわからないようにする）
- ログインIDそのものは保存せず、鍵付きハッシュだけを持つ（password_reset.hash_email と同じ考え方）
- 学生・教員のログイン画面（/login/）と管理画面（/admin/login/）の両方に使う
"""
from datetime import timedelta

from django.contrib.admin.forms import AdminAuthenticationForm
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .models import LoginFailure
from .password_reset import hash_email

LOGIN_LOCK_WINDOW = timedelta(minutes=15)
LOGIN_FAILURE_LIMIT_PER_ACCOUNT = 5
LOGIN_FAILURE_LIMIT_PER_IP = 20


def client_ip(request):
    # X-Forwarded-For は使わない（views._client_ip と同じ理由）
    if request is None:
        return None
    return request.META.get('REMOTE_ADDR') or None


def is_login_locked(login_id, ip_address):
    since = timezone.now() - LOGIN_LOCK_WINDOW
    recent = LoginFailure.objects.filter(created_at__gte=since)
    if login_id and recent.filter(login_hash=hash_email(login_id)).count() >= LOGIN_FAILURE_LIMIT_PER_ACCOUNT:
        return True
    if ip_address and recent.filter(ip_address=ip_address).count() >= LOGIN_FAILURE_LIMIT_PER_IP:
        return True
    return False


def record_login_failure(login_id, ip_address):
    LoginFailure.objects.create(login_hash=hash_email(login_id or ''), ip_address=ip_address)


def clear_login_failures(login_id):
    LoginFailure.objects.filter(login_hash=hash_email(login_id or '')).delete()


class LoginThrottleMixin:
    """AuthenticationForm に混ぜて使う。clean() の前後で失敗回数を確認・記録する。"""

    error_messages_locked = _(
        'ログインの失敗が続いたため、しばらくログインできません。%(minutes)s分ほど待ってから、もう一度お試しください。'
    )

    def clean(self):
        login_id = (self.cleaned_data.get('username') or '').strip()
        ip_address = client_ip(self.request)
        if is_login_locked(login_id, ip_address):
            raise ValidationError(
                self.error_messages_locked,
                code='login_locked',
                params={'minutes': int(LOGIN_LOCK_WINDOW.total_seconds() // 60)},
            )
        try:
            cleaned = super().clean()
        except ValidationError:
            record_login_failure(login_id, ip_address)
            raise
        clear_login_failures(login_id)
        return cleaned


class ThrottledAdminAuthenticationForm(LoginThrottleMixin, AdminAuthenticationForm):
    pass
