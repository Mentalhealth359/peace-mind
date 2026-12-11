"""
.env のメール設定（Amazon SES）を確認するため、テストメールを1通だけ送る管理コマンド。

使い方:
    python manage.py send_test_mail <宛先のメールアドレス>
"""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email

from mentalhealth.mailer import BACKEND_CONSOLE, MailError, send_mail


class Command(BaseCommand):
    help = ".env の設定で、テストメールを1通だけ送る"

    def add_arguments(self, parser):
        parser.add_argument('to', type=str, help='宛先（サンドボックス中は SES で認証済みのアドレスだけ）')

    def handle(self, *args, **options):
        to = options['to']
        try:
            validate_email(to)
        except ValidationError as error:
            raise CommandError('宛先のメールアドレスの形式が正しくありません。') from error
        try:
            send_mail(
                to=to,
                subject='【Peace Mind】テスト送信',
                body_text='Amazon SES の設定を確認するためのテストメールです。\n',
            )
        except MailError as error:
            raise CommandError(f"送信できませんでした。{error}") from error
        if settings.MAIL_BACKEND == BACKEND_CONSOLE:
            self.stdout.write(self.style.WARNING('MAIL_BACKEND=console なので、メールは送信していません。'))
            return
        self.stdout.write(self.style.SUCCESS('SES がメールを受け付けました。受信箱を確認してください。'))
