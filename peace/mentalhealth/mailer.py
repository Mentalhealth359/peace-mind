"""
メール送信の共通モジュール。アプリから送るメールは、すべてここの send_mail を通す。

Amazon SES の SMTP インターフェースを使う。接続先と認証情報は .env から settings.py が読み込む。
開発中は MAIL_BACKEND=console にすると、送信せずに本文をターミナルへ表示する。
"""
import logging
import re
import smtplib

from django.conf import settings
from django.core.mail import EmailMultiAlternatives

logger = logging.getLogger(__name__)

BACKEND_SES = 'ses'
BACKEND_CONSOLE = 'console'

# MAIL_BACKEND=ses のとき、.env で必須の変数。名前は settings.py の設定名と同じにしてある。
REQUIRED_SETTINGS = (
    'MAIL_FROM',
    'SES_SMTP_HOST',
    'SES_SMTP_PORT',
    'SES_SMTP_USER',
    'SES_SMTP_PASSWORD',
)

EMAIL_ADDRESS_PATTERN = re.compile(r"[^\s@<>'\"(),:;]+@[^\s@<>'\"(),:;]+")


class MailError(Exception):
    """メールを送れなかったことを呼び出し元に伝える例外の基底クラス。"""


class MailConfigError(MailError):
    """.env のメール設定が足りない、または正しくない。"""


class MailSendError(MailError):
    """SES への接続または送信に失敗した。"""


def validate_mail_settings() -> None:
    """メールの設定が正しいか確認する。問題があれば、変数名と理由を示して MailConfigError を出す。"""
    if settings.MAIL_BACKEND == BACKEND_CONSOLE:
        # 本番で有効になると、メールが届かないうえに再設定リンクがログに残ってしまう
        if not settings.DEBUG:
            raise MailConfigError(
                "MAIL_BACKEND=console は開発専用なので、本番設定（DEBUG=False。run.py prod を含む）では"
                "起動できません。.env の MAIL_BACKEND を ses にしてください。"
            )
        return
    if settings.MAIL_BACKEND != BACKEND_SES:
        raise MailConfigError(
            f"環境変数 MAIL_BACKEND の値が正しくありません: {settings.MAIL_BACKEND!r}"
            f"（使える値は {BACKEND_SES} と {BACKEND_CONSOLE}）"
        )
    missing = [name for name in REQUIRED_SETTINGS if not getattr(settings, name, '')]
    if missing:
        raise MailConfigError(
            f"メール送信に必要な環境変数が設定されていません: {', '.join(missing)}"
            "（.env に書いてください。書き方は .env.example を参照）"
        )
    if settings.EMAIL_PORT is None:
        raise MailConfigError("環境変数 SES_SMTP_PORT には数字を書いてください（例: 587）。")


def check_mail_on_startup() -> None:
    """サーバーの起動時に呼ぶ。設定に問題があれば止め、console モードなら警告を出す。"""
    validate_mail_settings()
    if settings.MAIL_BACKEND == BACKEND_CONSOLE:
        logger.warning("MAIL_BACKEND=console: メールは送信されず、ターミナルに表示されます")


def send_mail(to: str, subject: str, body_text: str, body_html: str | None = None) -> None:
    """宛先1人にメールを送る。失敗したらログに残し、MailError の派生クラスを出す。"""
    validate_mail_settings()
    message = EmailMultiAlternatives(subject=subject, body=body_text, to=[to])
    if body_html:
        message.attach_alternative(body_html, 'text/html')
    try:
        message.send(fail_silently=False)
    except (smtplib.SMTPException, OSError) as error:
        detail = _describe_error(error)
        logger.error("SES でのメール送信に失敗しました: %s", detail)
        # 元の例外には宛先のアドレスが入ることがある。呼び出し元のログに出ないよう、連鎖を切る
        raise MailSendError(detail) from None


def _describe_error(error: Exception) -> str:
    """
    ログに出してよい形のエラー説明を作る。
    SES のエラー文には宛先のアドレスが入ることがあり、そのまま残すと
    匿名相談の相談IDと学生のアドレスがログ上で結び付いてしまうため、アドレスは伏せる。
    """
    return EMAIL_ADDRESS_PATTERN.sub('[アドレス]', f"{type(error).__name__}: {error}")
