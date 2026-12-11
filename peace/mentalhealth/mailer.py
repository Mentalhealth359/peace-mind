"""
メール送信の共通モジュール。アプリから送るメールは、すべてここの send_mail を通す。

Amazon SES の SMTP インターフェースを使う。接続先と認証情報は .env から settings.py が読み込む。
"""
import logging
import re
import smtplib

from django.conf import settings
from django.core.mail import EmailMultiAlternatives

logger = logging.getLogger(__name__)

# .env で必須の変数。名前は settings.py の設定名と同じにしてある。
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
    """必須の設定がそろっているか確認する。足りなければ変数名を示して MailConfigError を出す。"""
    missing = [name for name in REQUIRED_SETTINGS if not getattr(settings, name, '')]
    if missing:
        raise MailConfigError(
            f"メール送信に必要な環境変数が設定されていません: {', '.join(missing)}"
            "（.env に書いてください。書き方は .env.example を参照）"
        )
    if settings.EMAIL_PORT is None:
        raise MailConfigError("環境変数 SES_SMTP_PORT には数字を書いてください（例: 587）。")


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
