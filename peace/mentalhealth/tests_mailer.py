"""メール送信（Amazon SES の SMTP）のテスト。SMTP 接続はモックするので、実際には送信しない。"""
import smtplib
from email import message_from_bytes, message_from_string
from email.policy import default as default_policy
from email.utils import parseaddr
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase, override_settings

from .mailer import (
    REQUIRED_SETTINGS,
    MailConfigError,
    MailSendError,
    check_mail_on_startup,
    send_mail,
    validate_mail_settings,
)
from .models import Conversation, Message, StudentProfile, Teacher
from .services import post_teacher_message

DUMMY_PASSWORD = 'dummy-smtp-password'
RECIPIENT = 'student@example.test'

SES_SETTINGS = {
    'MAIL_BACKEND': 'ses',
    'EMAIL_BACKEND': 'django.core.mail.backends.smtp.EmailBackend',
    'MAIL_FROM': 'no-reply@example.test',
    'SES_SMTP_HOST': 'ses.example.test',
    'SES_SMTP_PORT': '587',
    'SES_SMTP_USER': 'dummy-smtp-user',
    'SES_SMTP_PASSWORD': DUMMY_PASSWORD,
    'EMAIL_HOST': 'ses.example.test',
    'EMAIL_PORT': 587,
    'EMAIL_HOST_USER': 'dummy-smtp-user',
    'EMAIL_HOST_PASSWORD': DUMMY_PASSWORD,
    'EMAIL_USE_TLS': True,
    'EMAIL_USE_SSL': False,
    'DEFAULT_FROM_EMAIL': 'Peace Mind <no-reply@example.test>',
}

# SES の変数が1つも無い、開発用の console モード
CONSOLE_SETTINGS = {
    'DEBUG': True,
    'MAIL_BACKEND': 'console',
    'EMAIL_BACKEND': 'django.core.mail.backends.console.EmailBackend',
    'DEFAULT_FROM_EMAIL': 'no-reply@example.test',
    'EMAIL_PORT': None,
    **dict.fromkeys(REQUIRED_SETTINGS, ''),
}


def sent_message(smtp_class):
    """モックした SMTP 接続に渡された差出人・宛先・メール本体を取り出す。"""
    from_addr, recipients, raw = smtp_class.return_value.sendmail.call_args.args
    parse = message_from_bytes if isinstance(raw, bytes) else message_from_string
    # 表示名の付いた差出人は、smtplib が SMTP コマンド用にアドレスだけを取り出す
    return parseaddr(from_addr)[1], recipients, parse(raw, policy=default_policy)


@override_settings(**SES_SETTINGS)
class SendMailTests(SimpleTestCase):
    def setUp(self):
        patcher = patch('smtplib.SMTP', autospec=True)
        self.smtp_class = patcher.start()
        self.addCleanup(patcher.stop)
        self.connection = self.smtp_class.return_value

    def test_sends_to_ses_with_recipient_subject_and_body(self):
        send_mail(RECIPIENT, '件名テスト', '本文テスト')

        self.assertEqual(self.smtp_class.call_args.args[:2], ('ses.example.test', 587))
        self.connection.starttls.assert_called_once()
        self.connection.login.assert_called_once_with('dummy-smtp-user', DUMMY_PASSWORD)
        from_addr, recipients, message = sent_message(self.smtp_class)
        self.assertEqual(from_addr, 'no-reply@example.test')
        self.assertEqual(recipients, [RECIPIENT])
        self.assertEqual(message['From'], 'Peace Mind <no-reply@example.test>')
        self.assertEqual(message['Subject'], '件名テスト')
        self.assertEqual(message.get_content().strip(), '本文テスト')

    def test_html_body_is_added_as_alternative(self):
        send_mail(RECIPIENT, '件名', 'テキスト版', '<p>HTML版</p>')

        _, _, message = sent_message(self.smtp_class)
        self.assertEqual(message.get_content_type(), 'multipart/alternative')
        self.assertIn('テキスト版', message.get_body(('plain',)).get_content())
        self.assertIn('<p>HTML版</p>', message.get_body(('html',)).get_content())

    def test_ses_errors_are_logged_and_raised(self):
        errors = {
            '認証失敗': ('login', smtplib.SMTPAuthenticationError(535, b'Authentication Credentials Invalid')),
            '送信上限': ('sendmail', smtplib.SMTPDataError(454, b'Throttling failure: Daily message quota exceeded')),
            '未認証のアドレス': (
                'sendmail',
                smtplib.SMTPDataError(554, f'Email address is not verified: {RECIPIENT}'.encode()),
            ),
            '宛先の拒否': ('sendmail', smtplib.SMTPRecipientsRefused({RECIPIENT: (550, b'rejected')})),
            '切断': ('sendmail', TimeoutError('timed out')),
        }
        for name, (method, error) in errors.items():
            with self.subTest(name):
                self.connection.reset_mock(side_effect=True)
                self.connection.login.side_effect = None
                self.connection.sendmail.side_effect = None
                getattr(self.connection, method).side_effect = error

                with (
                    self.assertLogs('mentalhealth.mailer', level='ERROR') as logs,
                    self.assertRaises(MailSendError) as caught,
                ):
                    send_mail(RECIPIENT, '件名', '本文')

                self.assertIn(type(error).__name__, str(caught.exception))
                output = '\n'.join(logs.output) + str(caught.exception)
                self.assertNotIn(DUMMY_PASSWORD, output)
                self.assertNotIn(RECIPIENT, output)


@override_settings(**SES_SETTINGS)
class MailSettingsTests(SimpleTestCase):
    def test_complete_settings_are_accepted(self):
        validate_mail_settings()

    def test_missing_variable_is_named_in_error(self):
        for name in REQUIRED_SETTINGS:
            with (
                self.subTest(name),
                override_settings(**{name: ''}),
                self.assertRaisesMessage(MailConfigError, name),
            ):
                validate_mail_settings()

    def test_non_numeric_port_is_rejected(self):
        with (
            override_settings(SES_SMTP_PORT='abc', EMAIL_PORT=None),
            self.assertRaisesMessage(MailConfigError, 'SES_SMTP_PORT'),
        ):
            validate_mail_settings()

    def test_send_mail_does_not_connect_when_settings_are_missing(self):
        with (
            override_settings(SES_SMTP_PASSWORD=''),
            patch('smtplib.SMTP') as smtp_class,
            self.assertRaises(MailConfigError),
        ):
            send_mail(RECIPIENT, '件名', '本文')
        smtp_class.assert_not_called()


@override_settings(**CONSOLE_SETTINGS)
class ConsoleModeTests(SimpleTestCase):
    def test_starts_without_ses_variables_and_warns_once(self):
        with self.assertLogs('mentalhealth.mailer', level='WARNING') as logs:
            check_mail_on_startup()
        self.assertEqual(len(logs.output), 1)
        self.assertIn('メールは送信されず、ターミナルに表示されます', logs.output[0])

    def test_is_rejected_when_debug_is_false(self):
        with (
            override_settings(DEBUG=False),
            self.assertRaisesMessage(MailConfigError, 'MAIL_BACKEND=console は開発専用'),
        ):
            check_mail_on_startup()

    def test_body_is_printed_without_connecting_to_smtp(self):
        with (
            patch('smtplib.SMTP') as smtp_class,
            patch('sys.stdout', new_callable=StringIO) as stdout,
        ):
            send_mail(RECIPIENT, '件名', '本文 https://peace.example/reset/')
        smtp_class.assert_not_called()
        self.assertIn('本文 https://peace.example/reset/', stdout.getvalue())

    def test_command_does_not_claim_that_ses_accepted_the_mail(self):
        output = StringIO()
        with patch('sys.stdout', new_callable=StringIO):
            call_command('send_test_mail', RECIPIENT, stdout=output)
        self.assertIn('メールは送信していません', output.getvalue())


class MailBackendValueTests(SimpleTestCase):
    def test_unknown_value_is_rejected(self):
        for debug in (True, False):
            with (
                self.subTest(debug=debug),
                override_settings(**SES_SETTINGS | {'MAIL_BACKEND': 'foo', 'DEBUG': debug}),
                self.assertRaisesMessage(MailConfigError, "MAIL_BACKEND の値が正しくありません: 'foo'"),
            ):
                check_mail_on_startup()

    def test_ses_mode_starts_without_console_warning(self):
        with override_settings(**SES_SETTINGS), self.assertNoLogs('mentalhealth.mailer'):
            check_mail_on_startup()

    def test_ses_mode_still_requires_variables_in_debug(self):
        with (
            override_settings(**SES_SETTINGS | {'DEBUG': True, 'SES_SMTP_USER': ''}),
            self.assertRaisesMessage(MailConfigError, 'SES_SMTP_USER'),
        ):
            check_mail_on_startup()


@override_settings(**SES_SETTINGS)
class SendTestMailCommandTests(SimpleTestCase):
    def test_sends_exactly_one_mail_to_argument(self):
        with patch('smtplib.SMTP', autospec=True) as smtp_class:
            call_command('send_test_mail', RECIPIENT, stdout=StringIO())
        smtp_class.return_value.sendmail.assert_called_once()
        self.assertEqual(sent_message(smtp_class)[1], [RECIPIENT])

    def test_failure_is_reported_as_command_error(self):
        with (
            patch('smtplib.SMTP', side_effect=ConnectionRefusedError('refused')),
            self.assertLogs('mentalhealth.mailer', level='ERROR'),
            self.assertRaisesMessage(CommandError, 'ConnectionRefusedError'),
        ):
            call_command('send_test_mail', RECIPIENT)

    def test_invalid_address_is_rejected(self):
        with self.assertRaisesMessage(CommandError, '形式が正しくありません'):
            call_command('send_test_mail', 'not-an-address')


@override_settings(**SES_SETTINGS)
class CallerFailureTests(TestCase):
    def test_reply_is_saved_and_student_address_is_not_logged_when_ses_fails(self):
        user = get_user_model().objects.create_user('student', RECIPIENT, 'dummy-Passw0rd!')
        teacher = Teacher.objects.create(name='T', email='t@example.test', department='')
        conversation = Conversation.objects.create(
            student=StudentProfile.objects.create(user=user), teacher=teacher,
        )
        error = smtplib.SMTPDataError(554, f'Email address is not verified: {RECIPIENT}'.encode())
        with patch('smtplib.SMTP', autospec=True) as smtp_class:
            smtp_class.return_value.sendmail.side_effect = error
            with self.assertLogs('mentalhealth', level='ERROR') as logs:
                post_teacher_message(conversation, '返信')

        self.assertTrue(Message.objects.filter(conversation=conversation).exists())
        output = '\n'.join(logs.output)
        self.assertIn('Failed to send notification email', output)
        self.assertNotIn(RECIPIENT, output)
