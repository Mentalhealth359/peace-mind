from datetime import timedelta
from pathlib import Path

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import Conversation, Message, PasswordResetToken, StudentProfile, Teacher
from .password_reset import RATE_LIMIT_PER_EMAIL, RATE_LIMIT_PER_IP, hash_token
from .services import post_student_message, post_teacher_message
from .templatetags.help_contacts import CONTACTS
from .views import AICHAT_RUNTIME_FILES, TRANSFORMERS_SCRIPT_URL

User = get_user_model()

AICHAT_STATIC = Path(__file__).resolve().parent / 'static/mentalhealth/aichat'

TEST_SETTINGS = dict(
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    DEFAULT_FROM_EMAIL='system@peace-mind.test',
    MAIL_BACKEND='ses',
    MAIL_FROM='system@peace-mind.test',
    SES_SMTP_HOST='ses.example.test',
    SES_SMTP_PORT='587',
    SES_SMTP_USER='dummy-smtp-user',
    SES_SMTP_PASSWORD='dummy-smtp-password',
    EMAIL_PORT=587,
    SITE_BASE_URL='https://peace.example',
    SEND_EMAIL_IN_BACKGROUND=False,
)


def extract_reset_path(body):
    base = 'https://peace.example'
    url = next(line for line in body.splitlines() if line.startswith(base + '/password-reset/'))
    return url[len(base):]


@override_settings(**TEST_SETTINGS)
class PasswordResetTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('taro', 'taro@std.kiis.ac.jp', 'old-Passw0rd!')

    def request_reset(self, email, ip='10.0.0.1'):
        return self.client.post(reverse('mentalhealth:password_reset'), {'email': email}, REMOTE_ADDR=ip)

    def set_new_password(self, path, password='brand-New-pass-42'):
        self.client.get(path)
        return self.client.post(reverse('mentalhealth:password_reset_set'), {
            'new_password1': password, 'new_password2': password,
        })

    def test_login_page_has_forgot_password_link(self):
        response = self.client.get(reverse('mentalhealth:login'))
        self.assertContains(response, reverse('mentalhealth:password_reset'))

    def test_same_response_for_registered_and_unknown_email(self):
        known = self.request_reset('taro@std.kiis.ac.jp')
        unknown = self.request_reset('nobody@std.kiis.ac.jp')
        self.assertRedirects(known, reverse('mentalhealth:password_reset_sent'))
        self.assertRedirects(unknown, reverse('mentalhealth:password_reset_sent'))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['taro@std.kiis.ac.jp'])
        self.assertEqual(mail.outbox[0].from_email, 'system@peace-mind.test')

    def test_only_token_hash_is_stored(self):
        self.request_reset('taro@std.kiis.ac.jp')
        raw = extract_reset_path(mail.outbox[0].body).strip('/').split('/')[-1]
        token = PasswordResetToken.objects.get()
        self.assertNotEqual(token.token_hash, raw)
        self.assertEqual(token.token_hash, hash_token(raw))
        self.assertAlmostEqual(token.expires_at - token.created_at, timedelta(minutes=30), delta=timedelta(seconds=5))

    def test_reset_flow_changes_password_and_link_works_only_once(self):
        self.request_reset('taro@std.kiis.ac.jp')
        path = extract_reset_path(mail.outbox[0].body)

        # トークン付きURLはすぐにトークンを含まないURLへリダイレクトする
        landing = self.client.get(path)
        self.assertRedirects(landing, reverse('mentalhealth:password_reset_set'))
        self.assertEqual(landing['Referrer-Policy'], 'no-referrer')

        response = self.set_new_password(path)
        self.assertRedirects(response, reverse('mentalhealth:password_reset_complete'))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('brand-New-pass-42'))

        # 2回目は使えない
        response = self.set_new_password(path, 'another-Pass-77')
        self.assertContains(response, 'このリンクは使えません')
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('brand-New-pass-42'))

    def test_expired_link_is_rejected(self):
        self.request_reset('taro@std.kiis.ac.jp')
        path = extract_reset_path(mail.outbox[0].body)
        PasswordResetToken.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        response = self.set_new_password(path)
        self.assertContains(response, 'このリンクは使えません')
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('old-Passw0rd!'))

    def test_bogus_token_is_rejected(self):
        response = self.set_new_password('/password-reset/not-a-real-token/')
        self.assertContains(response, 'このリンクは使えません')

    def test_using_one_link_invalidates_other_links(self):
        self.request_reset('taro@std.kiis.ac.jp')
        self.request_reset('taro@std.kiis.ac.jp')
        first, second = (extract_reset_path(m.body) for m in mail.outbox)
        self.set_new_password(second)
        response = self.set_new_password(first, 'another-Pass-77')
        self.assertContains(response, 'このリンクは使えません')

    def test_rate_limit_per_email_applies_to_unknown_emails_too(self):
        for email in ('taro@std.kiis.ac.jp', 'nobody@std.kiis.ac.jp'):
            for i in range(RATE_LIMIT_PER_EMAIL):
                self.request_reset(email, ip=f'10.0.1.{i}')
            response = self.request_reset(email, ip='10.0.2.1')
            self.assertEqual(response.status_code, 429)
        self.assertEqual(len(mail.outbox), RATE_LIMIT_PER_EMAIL)

    def test_rate_limit_per_ip(self):
        for i in range(RATE_LIMIT_PER_IP):
            self.request_reset(f'user{i}@std.kiis.ac.jp', ip='10.9.9.9')
        response = self.request_reset('taro@std.kiis.ac.jp', ip='10.9.9.9')
        self.assertEqual(response.status_code, 429)
        self.assertEqual(len(mail.outbox), 0)


class PageRenderTests(TestCase):
    PUBLIC_PAGES = [
        'index_page', 'stress_page', 'depression_page', 'anxiety_page', 'resultanxiety_page',
        'takecare_page', 'aichat_page', 'login', 'signup_page', 'password_reset',
    ]

    def test_public_pages_render_with_login_link(self):
        for name in self.PUBLIC_PAGES:
            response = self.client.get(reverse(f'mentalhealth:{name}'))
            self.assertEqual(response.status_code, 200, name)
            self.assertContains(response, 'calm.css')
            self.assertContains(response, reverse('mentalhealth:login'))
            self.assertNotContains(response, 'ログアウト')

    def test_pages_show_account_menu_when_logged_in(self):
        self.client.force_login(User.objects.create_user('s', 's@example.com', 'pw-123456!'))
        for name in self.PUBLIC_PAGES[:7] + ['soudan_page']:
            response = self.client.get(reverse(f'mentalhealth:{name}'))
            self.assertEqual(response.status_code, 200, name)
            self.assertContains(response, 'ログアウト')

    def test_inner_pages_have_back_button(self):
        for name in self.PUBLIC_PAGES[1:]:
            self.assertContains(self.client.get(reverse(f'mentalhealth:{name}')), 'class="back-btn"')

    def test_static_files_are_versioned_to_avoid_stale_cache(self):
        html = self.client.get(reverse('mentalhealth:index_page')).content.decode()
        self.assertRegex(html, r'css/calm\.css\?v=\d+')
        self.assertRegex(html, r'js/peace\.js\?v=\d+')

    def test_home_explains_breathing_guide(self):
        response = self.client.get(reverse('mentalhealth:index_page'))
        self.assertContains(response, '1分間の呼吸ガイド')
        self.assertContains(response, 'breath-steps')
        self.assertContains(response, 'id="moodReply"')

    def test_ai_chat_uses_light_model_and_auto_clears(self):
        html = self.client.get(reverse('mentalhealth:aichat_page')).content.decode()
        self.assertIn('id="endBtn"', html)
        self.assertIn('mentalhealth/aichat/chat.js', html)
        html += (AICHAT_STATIC / 'chat.js').read_text(encoding='utf-8')
        self.assertIn('IDLE_LIMIT_MS = 5 * 60 * 1000', html)
        self.assertIn('"pagehide"', html)
        # 会話を localStorage などに保存していないこと
        self.assertNotRegex(html, r'(localStorage|sessionStorage)\.')
        self.assertNotIn('.setItem(', html)

    def test_reveal_identity_page_renders_for_staff(self):
        staff = User.objects.create_user('staff', 'staff@example.com', 'pw-123456!', is_staff=True)
        staff.user_permissions.add(Permission.objects.get(codename='reveal_identity'))
        student = StudentProfile.objects.create(user=User.objects.create_user('x', 'x@example.com', 'pw-123456!'))
        teacher = Teacher.objects.create(name='T', email='t@example.com', department='')
        conversation = Conversation.objects.create(student=student, teacher=teacher)
        self.client.force_login(staff)
        response = self.client.get(reverse('mentalhealth:reveal_identity', args=[conversation.anonymous_code]))
        self.assertContains(response, conversation.student_label)


class SignupTests(TestCase):
    def signup(self, username, email):
        return self.client.post(reverse('mentalhealth:signup_page'), {
            'username': username, 'email': email,
            'password1': 'quiet-Forest-82', 'password2': 'quiet-Forest-82',
        })

    def test_any_email_domain_can_sign_up(self):
        response = self.signup('gmailuser', 'someone@gmail.com')
        # アカウントは相談のために作るので、登録後は相談ページへ
        self.assertRedirects(response, reverse('mentalhealth:soudan_page'))
        self.assertTrue(User.objects.filter(email='someone@gmail.com').exists())

    def test_signup_returns_to_next_but_never_to_external_site(self):
        data = {'username': 'u1', 'email': 'u1@gmail.com', 'password1': 'quiet-Forest-82', 'password2': 'quiet-Forest-82'}
        response = self.client.post(reverse('mentalhealth:signup_page'), {**data, 'next': '/takecare/'})
        self.assertRedirects(response, '/takecare/')
        self.client.logout()
        data.update(username='u2', email='u2@gmail.com')
        response = self.client.post(reverse('mentalhealth:signup_page'), {**data, 'next': 'https://evil.example/'})
        self.assertRedirects(response, reverse('mentalhealth:soudan_page'))

    def test_duplicate_email_is_rejected(self):
        self.signup('first', 'someone@gmail.com')
        response = self.signup('second', 'SOMEONE@gmail.com')
        self.assertContains(response, 'このメールアドレスは既に登録されています。')


class AccountRequirementTests(TestCase):
    def test_features_other_than_consultation_work_without_account(self):
        for name in ['index_page', 'stress_page', 'depression_page', 'anxiety_page', 'takecare_page', 'aichat_page']:
            response = self.client.get(reverse(f'mentalhealth:{name}'))
            self.assertEqual(response.status_code, 200, name)

    def test_consultation_asks_anonymous_user_to_create_account(self):
        response = self.client.get(reverse('mentalhealth:soudan_page'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'mentalhealth/soudan_gate.html')
        self.assertContains(response, reverse('mentalhealth:signup_page') + '?next=/soudan/')
        self.assertContains(response, 'アカウントを作成して相談する')

    def test_anonymous_post_to_consultation_creates_nothing(self):
        teacher = Teacher.objects.create(name='T', email='t@example.com', department='')
        response = self.client.post(reverse('mentalhealth:soudan_page'), {'teacher_id': teacher.id, 'message': 'hi'})
        self.assertTemplateUsed(response, 'mentalhealth/soudan_gate.html')
        self.assertFalse(Message.objects.exists())


class AccountPageTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('hanako', 'hanako@gmail.com', 'old-Passw0rd!')

    def test_account_page_requires_login(self):
        response = self.client.get(reverse('mentalhealth:account'))
        self.assertRedirects(response, reverse('mentalhealth:login') + '?next=/account/')

    def test_account_page_shows_own_registered_info(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse('mentalhealth:account'))
        self.assertContains(response, 'hanako')
        self.assertContains(response, 'hanako@gmail.com')
        self.assertContains(response, '学生')

    def test_password_change(self):
        self.client.login(username='hanako@gmail.com', password='old-Passw0rd!')
        response = self.client.post(reverse('mentalhealth:password_change'), {
            'old_password': 'old-Passw0rd!',
            'new_password1': 'brand-New-pass-42',
            'new_password2': 'brand-New-pass-42',
        })
        self.assertRedirects(response, reverse('mentalhealth:account') + '?changed=1')
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('brand-New-pass-42'))
        # 変更後もログインしたまま、完了メッセージが出る
        self.assertContains(self.client.get(response.url), 'パスワードを変更しました')


@override_settings(**TEST_SETTINGS)
class StudentPrivacyTests(TestCase):
    STUDENT_EMAIL = 'hanako.yamada@std.kiis.ac.jp'
    STUDENT_USERNAME = 'HanakoYamada'
    TEACHER_EMAIL = 'counselor@gmail.com'

    def setUp(self):
        self.student_user = User.objects.create_user(
            self.STUDENT_USERNAME, self.STUDENT_EMAIL, 'pw-123456!', first_name='Hanako', last_name='Yamada',
        )
        self.student = StudentProfile.objects.create(user=self.student_user, real_name='山田花子', real_email=self.STUDENT_EMAIL)
        teacher_user = User.objects.create_user('counselor', self.TEACHER_EMAIL, 'pw-123456!')
        self.teacher = Teacher.objects.create(name='相談 先生', email=self.TEACHER_EMAIL, department='', user=teacher_user)
        self.conversation = Conversation.objects.create(student=self.student, teacher=self.teacher)
        Message.objects.create(conversation=self.conversation, sender_role=Message.SENDER_STUDENT, content='こんにちは')

    def assert_no_student_identity(self, text):
        for secret in (self.STUDENT_EMAIL, self.STUDENT_USERNAME, 'Hanako', 'Yamada', '山田花子'):
            self.assertNotIn(secret, text)

    def test_teacher_pages_never_contain_student_identity(self):
        self.client.force_login(self.teacher.user)
        inbox = self.client.get(reverse('mentalhealth:teacher_inbox'))
        thread = self.client.get(reverse('mentalhealth:teacher_thread', args=[self.conversation.anonymous_code]))
        for response in (inbox, thread):
            self.assertEqual(response.status_code, 200)
            self.assert_no_student_identity(response.content.decode())
            self.assertContains(response, self.conversation.student_label)

    def test_teacher_templates_receive_no_model_objects(self):
        # 画面に出さないだけでなく、テンプレートに渡すデータにも身元にたどれるものを含めない
        self.client.force_login(self.teacher.user)
        thread = self.client.get(reverse('mentalhealth:teacher_thread', args=[self.conversation.anonymous_code]))
        inbox = self.client.get(reverse('mentalhealth:teacher_inbox'))
        for value in (thread.context['thread'], *thread.context['messages_list'], *inbox.context['conversations']):
            self.assertIsInstance(value, dict)
            self.assert_no_student_identity(repr(value))
        self.assertNotIn('conversation', thread.context)

    def test_student_label_format(self):
        self.assertRegex(self.conversation.student_label, r'^学生 #[0-9A-F]{8}$')

    def test_teacher_notification_is_sent_by_system_without_student_identity(self):
        post_student_message(self.conversation, 'もう一通')
        self.assertEqual(len(mail.outbox), 1)
        msg = mail.outbox[0]
        self.assertEqual(msg.to, [self.TEACHER_EMAIL])
        self.assertEqual(msg.from_email, 'system@peace-mind.test')
        self.assertEqual(msg.reply_to, [])
        self.assertEqual(msg.cc, [])
        self.assert_no_student_identity(msg.subject + msg.body)
        self.assertNotIn('もう一通', msg.body)

    def test_student_notification_is_sent_by_system_without_teacher_email(self):
        post_teacher_message(self.conversation, '返信です')
        self.assertEqual(len(mail.outbox), 1)
        msg = mail.outbox[0]
        self.assertEqual(msg.to, [self.STUDENT_EMAIL])
        self.assertEqual(msg.from_email, 'system@peace-mind.test')
        self.assertEqual(msg.reply_to, [])
        self.assertNotIn(self.TEACHER_EMAIL, msg.subject + msg.body)
        self.assertNotIn('返信です', msg.body)

    def test_student_pages_never_contain_teacher_email(self):
        self.client.force_login(self.student_user)
        hub = self.client.get(reverse('mentalhealth:soudan_page'))
        thread = self.client.get(reverse('mentalhealth:soudan_thread', args=[self.conversation.anonymous_code]))
        for response in (hub, thread):
            self.assertEqual(response.status_code, 200)
            self.assertNotContains(response, self.TEACHER_EMAIL)

    def test_notifications_are_throttled_per_conversation(self):
        post_student_message(self.conversation, '1')
        post_student_message(self.conversation, '2')
        self.assertEqual(len(mail.outbox), 1)
        Conversation.objects.filter(pk=self.conversation.pk).update(
            teacher_notified_at=timezone.now() - timedelta(minutes=16)
        )
        post_student_message(self.conversation, '3')
        self.assertEqual(len(mail.outbox), 2)

    def test_teacher_cannot_open_other_teachers_thread(self):
        other = Teacher.objects.create(
            name='別の先生', email='other@gmail.com', department='',
            user=User.objects.create_user('other', 'other@gmail.com', 'pw-123456!'),
        )
        self.client.force_login(other.user)
        response = self.client.get(reverse('mentalhealth:teacher_thread', args=[self.conversation.anonymous_code]))
        self.assertEqual(response.status_code, 404)


# ==========================================
# セキュリティ監査（SECURITY_AUDIT.md）の対応分
# ==========================================
import io  # noqa: E402
import json  # noqa: E402
import tempfile  # noqa: E402
from pathlib import Path  # noqa: E402

from django.conf import settings  # noqa: E402
from django.core.management import call_command  # noqa: E402
from django.core.management.base import CommandError  # noqa: E402

from .login_throttle import LOGIN_FAILURE_LIMIT_PER_ACCOUNT, LOGIN_FAILURE_LIMIT_PER_IP  # noqa: E402
from .models import IdentityAccessLog, LoginFailure  # noqa: E402


class LoginThrottleTests(TestCase):
    """M-2: ログインの総当たり対策。"""
    EMAIL = 'throttle@example.test'
    PASSWORD = 'correct-Horse-42'

    def setUp(self):
        User.objects.create_user('throttle', self.EMAIL, self.PASSWORD, is_staff=True)

    def login(self, password, email=None, ip='10.0.0.1'):
        return self.client.post(reverse('mentalhealth:login'), {
            'username': email or self.EMAIL, 'password': password,
        }, REMOTE_ADDR=ip)

    def test_account_is_locked_after_repeated_failures_even_with_correct_password(self):
        for _ in range(LOGIN_FAILURE_LIMIT_PER_ACCOUNT):
            self.assertEqual(self.login('wrong').status_code, 200)
        response = self.login(self.PASSWORD)
        self.assertEqual(response.status_code, 200)  # ログインできずフォームが再表示される
        self.assertContains(response, 'しばらくログインできません')
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_lock_expires_after_window(self):
        for _ in range(LOGIN_FAILURE_LIMIT_PER_ACCOUNT):
            self.login('wrong')
        LoginFailure.objects.update(created_at=timezone.now() - timedelta(minutes=16))
        self.assertEqual(self.login(self.PASSWORD).status_code, 302)

    def test_success_clears_failures(self):
        for _ in range(LOGIN_FAILURE_LIMIT_PER_ACCOUNT - 1):
            self.login('wrong')
        self.assertEqual(self.login(self.PASSWORD).status_code, 302)
        self.assertEqual(LoginFailure.objects.count(), 0)

    def test_ip_is_locked_after_many_failures_across_accounts(self):
        for i in range(LOGIN_FAILURE_LIMIT_PER_IP):
            self.login('wrong', email=f'nobody{i}@example.test')
        self.assertContains(self.login(self.PASSWORD), 'しばらくログインできません')
        # 別のIPからは影響を受けない
        self.assertEqual(self.login(self.PASSWORD, ip='10.0.0.2').status_code, 302)

    def test_login_id_is_not_stored_in_plain_text(self):
        self.login('wrong')
        self.assertNotIn(self.EMAIL, LoginFailure.objects.get().login_hash)

    def test_admin_login_is_throttled_too(self):
        url = reverse('admin:login')
        for _ in range(LOGIN_FAILURE_LIMIT_PER_ACCOUNT):
            self.client.post(url, {'username': 'throttle', 'password': 'wrong'}, REMOTE_ADDR='10.0.0.9')
        response = self.client.post(url, {'username': 'throttle', 'password': self.PASSWORD}, REMOTE_ADDR='10.0.0.9')
        self.assertContains(response, 'しばらくログインできません')


class AiChatSecurityTests(TestCase):
    """M-3: Transformers.js のバージョン固定・integrity と、AIチャットの CSP・COOP/COEP。"""

    def runtime(self, name):
        return self.client.get(reverse('mentalhealth:aichat_runtime', args=[name]))

    def test_library_is_pinned_with_integrity(self):
        models = (AICHAT_STATIC / 'models.js').read_text(encoding='utf-8')
        self.assertRegex(TRANSFORMERS_SCRIPT_URL, r'@huggingface/transformers@\d+\.\d+\.\d+/')
        self.assertIn(f'"{TRANSFORMERS_SCRIPT_URL}"', models)
        self.assertRegex(models, r'"sha384-[A-Za-z0-9+/=]{64}"')

    def test_page_csp_blocks_all_connections(self):
        response = self.client.get(reverse('mentalhealth:aichat_page'))
        csp = response['Content-Security-Policy']
        nonce = response.context['csp_nonce']
        self.assertIn(f"'nonce-{nonce}'", csp)
        self.assertIn("connect-src 'none'", csp)
        self.assertNotIn('unsafe-eval', csp)
        html = response.content.decode()
        # ページ内のすべての <script> に nonce が付いている（外部ファイルの読み込みを除く）
        self.assertEqual(html.count('<script>'), 0)
        self.assertGreaterEqual(html.count(f'nonce="{nonce}"'), 2)

    def test_worker_csp_allows_only_library_and_models(self):
        csp = self.runtime('worker.js')['Content-Security-Policy']
        connect = next(part for part in csp.split(';') if 'connect-src' in part).split()[1:]
        self.assertEqual(connect, [
            "'self'", TRANSFORMERS_SCRIPT_URL,
            'https://huggingface.co', 'https://*.huggingface.co', 'https://*.hf.co',
        ])
        self.assertNotIn("'unsafe-eval'", csp)

    def test_isolation_headers_only_on_ai_chat(self):
        page = self.client.get(reverse('mentalhealth:aichat_page'))
        for response in [page, *(self.runtime(name) for name in AICHAT_RUNTIME_FILES)]:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response['Cross-Origin-Embedder-Policy'], 'require-corp')
            self.assertEqual(response['Cross-Origin-Opener-Policy'], 'same-origin')
        for name in ['index_page', 'stress_page', 'takecare_page', 'login', 'signup_page']:
            self.assertNotIn('Cross-Origin-Embedder-Policy', self.client.get(reverse(f'mentalhealth:{name}')))

    def test_page_tells_script_the_display_language(self):
        # chat.js は <html lang> を見て、モデルとAIへの指示の言語を決める
        for language in ['ja', 'en']:
            html = self.client.get(reverse('mentalhealth:aichat_page'), HTTP_ACCEPT_LANGUAGE=language).content.decode()
            self.assertIn(f'<html lang="{language}">', html)

    def test_runtime_serves_only_listed_files(self):
        self.assertEqual(self.runtime('worker.js')['Content-Type'], 'text/javascript; charset=utf-8')
        for name in ['models.js', 'settings.py', '..%2fviews.py']:
            self.assertEqual(self.runtime(name).status_code, 404)


class HelpContactTests(TestCase):
    """命に関わる相談先が、いつも正しく表示されること。"""

    def page(self, name, language):
        return self.client.get(reverse(f'mentalhealth:{name}'), HTTP_ACCEPT_LANGUAGE=language).content.decode()

    def strip(self, language):
        html = self.page('aichat_page', language)
        return html[html.index('<aside class="contact-strip"'):html.index('</aside>')]

    def assert_callable(self, html, *names):
        for name in names:
            self.assertIn(f'href="tel:{CONTACTS[name].replace("-", "")}">{CONTACTS[name]}</a>', html)

    def test_ai_chat_shows_contacts_in_japanese(self):
        strip = self.strip('ja')
        self.assert_callable(strip, 'ambulance', 'police', 'yorisoi')
        self.assertIn('24時間・無料', strip)
        self.assertNotIn('TELL', strip)

    def test_ai_chat_shows_contacts_in_english(self):
        strip = self.strip('en')
        self.assert_callable(strip, 'ambulance', 'police', 'yorisoi', 'tell')
        self.assertIn('press 2 at the voice guide, 10 a.m.–10 p.m. daily', strip)
        self.assertIn('English may not be available at some times', strip)
        self.assertIn('href="https://telljp.com/tell-hours/" target="_blank"', strip)

    def test_foreign_language_line_is_never_described_as_24_hours(self):
        for language in ['en']:
            for name in ['index_page', 'soudan_page', 'aichat_page', 'depression_page']:
                html = self.page(name, language)
                self.assertNotRegex(html, r'24時間|24 hours', f'{language} {name}')

    def test_numbers_are_written_only_in_one_file(self):
        app = Path(__file__).resolve().parent
        numbers = [form for value in CONTACTS.values() if len(value) > 3 for form in (value, value.replace('-', ''))]
        for path in app.rglob('*'):
            if path.suffix in {'.py', '.html', '.js', '.mjs', '.po'}:
                text = path.read_text(encoding='utf-8')
                self.assertFalse([number for number in numbers if number in text], path)


class LanguageMenuTests(TestCase):
    """翻訳を準備中の言語は、メニューに出すが選べないこと。"""

    def test_upcoming_languages_are_shown_but_cannot_be_selected(self):
        html = self.client.get(reverse('mentalhealth:index_page')).content.decode()
        self.assertIn('準備中', html)
        for code, name in settings.UPCOMING_LANGUAGES:
            self.assertIn(f'<span lang="{code}">{name}</span>', html)
            self.assertNotIn(f'value="{code}"', html)
        for code in ['ja', 'en']:
            self.assertIn(f'value="{code}"', html)

    def test_upcoming_languages_fall_back_to_japanese(self):
        for code, _ in settings.UPCOMING_LANGUAGES:
            # ブラウザーの言語設定
            response = self.client.get(reverse('mentalhealth:index_page'), HTTP_ACCEPT_LANGUAGE=code)
            self.assertContains(response, '<html lang="ja">')
            # 以前に選んで、クッキーに残っている言語
            self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = code
            self.assertContains(self.client.get(reverse('mentalhealth:index_page')), '<html lang="ja">')
            del self.client.cookies[settings.LANGUAGE_COOKIE_NAME]


class RevealIdentityPermissionTests(TestCase):
    """L-4: 本人特定は is_staff だけではできず、専用の権限が必要。"""

    def setUp(self):
        student = StudentProfile.objects.create(
            user=User.objects.create_user('st', 'st@example.test', 'pw-123456!'), real_name='架空 学生',
        )
        teacher = Teacher.objects.create(name='T', email='t@example.test', department='')
        self.conversation = Conversation.objects.create(student=student, teacher=teacher)
        self.url = reverse('mentalhealth:reveal_identity', args=[self.conversation.anonymous_code])

    def test_staff_without_permission_is_forbidden(self):
        self.client.force_login(User.objects.create_user('s1', 's1@example.test', 'pw-123456!', is_staff=True))
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url, {'reason': 'x'}).status_code, 403)
        self.assertEqual(IdentityAccessLog.objects.count(), 0)

    def test_staff_with_permission_can_reveal_and_is_logged(self):
        staff = User.objects.create_user('s2', 's2@example.test', 'pw-123456!', is_staff=True)
        staff.user_permissions.add(Permission.objects.get(codename='reveal_identity'))
        self.client.force_login(staff)
        self.assertContains(self.client.post(self.url, {'reason': '確認'}), '架空 学生')
        self.assertEqual(IdentityAccessLog.objects.count(), 1)


class MessageLengthTests(TestCase):
    """L-3: メッセージの長さの上限。"""

    def test_too_long_message_is_rejected(self):
        user = User.objects.create_user('st', 'st@example.test', 'pw-123456!')
        teacher = Teacher.objects.create(name='T', email='t@example.test', department='')
        self.client.force_login(user)
        response = self.client.post(reverse('mentalhealth:soudan_page'), {
            'teacher_id': teacher.id, 'message': 'あ' * (Message.MAX_CONTENT_LENGTH + 1),
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Message.objects.count(), 0)
        ok = self.client.post(reverse('mentalhealth:soudan_page'), {
            'teacher_id': teacher.id, 'message': 'あ' * Message.MAX_CONTENT_LENGTH,
        })
        self.assertEqual(ok.status_code, 302)
        self.assertEqual(Message.objects.count(), 1)


class TeacherSeedTests(TestCase):
    """マイグレーションに実在の教員を書かず、管理コマンドで投入する。"""

    def test_migrations_do_not_seed_teachers(self):
        self.assertEqual(Teacher.objects.count(), 0)

    def test_seed_teachers_from_file_outside_repo(self):
        records = [{'name': '架空 教員', 'email': 'kakuu@example.test', 'department': 'ダミー学部', 'position': '教授'}]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'teachers.json'
            path.write_text(json.dumps(records), encoding='utf-8')
            out = io.StringIO()
            call_command('seed_teachers', str(path), stdout=out)
            call_command('seed_teachers', str(path), stdout=out)  # 2回目は更新になる
        self.assertEqual(Teacher.objects.get().name, '架空 教員')
        self.assertNotIn('kakuu@example.test', out.getvalue())

    def test_seed_teachers_refuses_file_inside_repo(self):
        inside = Path(settings.BASE_DIR) / 'teachers.json'
        with self.assertRaises(CommandError):
            call_command('seed_teachers', str(inside), stdout=io.StringIO())

    def test_link_teacher_login_refuses_duplicate_email(self):
        """L-2: 同じメールアドレスの別ユーザーがいたら、教員アカウントを紐付けない。"""
        Teacher.objects.create(name='T', email='t@example.test', department='')
        User.objects.create_user('squatter', 'T@example.test', 'pw-123456!')
        with self.assertRaises(CommandError):
            call_command('link_teacher_login', 't@example.test', 'teacher', stdout=io.StringIO())
        self.assertIsNone(Teacher.objects.get().user)


@override_settings(DEBUG=True)
class DevSeedTests(TestCase):
    def test_seed_dev_data_creates_three_roles_and_can_rerun(self):
        out = io.StringIO()
        call_command('seed_dev_data', '--password', 'dev-Pass-123', stdout=out)
        call_command('seed_dev_data', '--password', 'dev-Pass-123', stdout=out)
        self.assertEqual(Teacher.objects.filter(user__isnull=False).count(), 2)
        self.assertEqual(StudentProfile.objects.count(), 2)
        self.assertEqual(Conversation.objects.count(), 3)
        self.assertEqual(Message.objects.count(), 6)
        counselor = User.objects.get(username='counselor')
        self.assertTrue(counselor.is_staff and not counselor.is_superuser)
        self.assertTrue(counselor.has_perm('mentalhealth.reveal_identity'))
        self.assertFalse(User.objects.exclude(email__endswith='@example.test').exists())

    @override_settings(DEBUG=False)
    def test_seed_dev_data_refuses_when_not_debug(self):
        with self.assertRaises(CommandError):
            call_command('seed_dev_data', stdout=io.StringIO())
