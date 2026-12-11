"""LINE 通知と連携のテスト。LINE の API は、このファイルの中で動かす偽のサーバーに差し替える。"""
import base64
import hashlib
import hmac
import json
import threading
import time
import uuid
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .line_notify import linking, messages
from .line_notify.notifier import notify_new_consultation
from .models import (
    Conversation,
    LineLinkCode,
    LineLinkFailure,
    Message,
    StudentProfile,
    Teacher,
)
from .services import post_student_message
from .tests import TEST_SETTINGS

User = get_user_model()

TOKEN = 'dummy-line-token'
SECRET = 'dummy-line-secret'
LINE_USER_A = 'U' + 'a' * 32
LINE_USER_B = 'U' + 'b' * 32
SLOW_SECONDS = 1.0

LINE_SETTINGS = TEST_SETTINGS | {
    'LINE_NOTIFY_ENABLED': True,
    'LINE_CHANNEL_ACCESS_TOKEN': TOKEN,
    'LINE_CHANNEL_SECRET': SECRET,
    'LINE_BOT_BASIC_ID': '@dummybot',
    'LINE_TIMEOUT_SEC': 5.0,
}


class FakeLineServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        super().__init__(('127.0.0.1', 0), FakeLineHandler)
        self.requests = []
        self.failing_users = set()
        self.is_slow = False

    @property
    def url(self):
        return f'http://127.0.0.1:{self.server_port}'

    def bodies(self, path):
        return [body for request_path, _headers, body in self.requests if request_path == path]


class FakeLineHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.server.requests.append((self.path, dict(self.headers), body))
        if self.server.is_slow:
            time.sleep(SLOW_SECONDS)
        is_failure = body.get('to') in self.server.failing_users
        payload = json.dumps({'message': 'dummy failure'} if is_failure else {'sentMessages': [{'id': '1'}]}).encode()
        try:
            self.send_response(500 if is_failure else 200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except ConnectionError:
            pass  # タイムアウトのテストでは、先に相手が切断する

    def log_message(self, *args):
        pass


class LineTestCase(TestCase):
    def setUp(self):
        self.server = FakeLineServer()
        threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        overrides = override_settings(**LINE_SETTINGS, LINE_API_HOST=self.server.url)
        overrides.enable()
        self.addCleanup(overrides.disable)

        self.teacher = self.create_teacher('teacher-a', '架空 一郎')
        self.other_teacher = self.create_teacher('teacher-b', '架空 花子')

    def create_teacher(self, username, name):
        email = f'{username}@example.test'
        user = User.objects.create_user(username, email, 'dummy-Passw0rd!')
        return Teacher.objects.create(name=name, email=email, department='', user=user)

    def link(self, teacher, line_user_id):
        teacher.line_user_id = line_user_id
        teacher.line_linked_at = timezone.now()
        teacher.save()

    def linked_user_id(self, teacher):
        return Teacher.objects.get(pk=teacher.pk).line_user_id

    def replies(self):
        return [body['messages'][0]['text'] for body in self.server.bodies('/v2/bot/message/reply')]

    def pushed_to(self):
        return [body['to'] for body in self.server.bodies('/v2/bot/message/push')]


class WebhookTests(LineTestCase):
    def post_raw(self, body, signature=None):
        if signature is None:
            signature = base64.b64encode(hmac.new(SECRET.encode(), body, hashlib.sha256).digest()).decode()
        return self.client.post(
            '/line/webhook', body, content_type='application/json', headers={'X-Line-Signature': signature},
        )

    def post_event(self, event_type, line_user_id=LINE_USER_A, source=None, **fields):
        event = {
            'type': event_type,
            'mode': 'active',
            'timestamp': 1700000000000,
            'webhookEventId': 'dummy-event',
            'deliveryContext': {'isRedelivery': False},
            'source': source or {'type': 'user', 'userId': line_user_id},
            **fields,
        }
        response = self.post_raw(json.dumps({'destination': 'dummy', 'events': [event]}).encode())
        self.assertEqual(response.status_code, 200)

    def send_text(self, text, line_user_id=LINE_USER_A, source=None):
        message = {'type': 'text', 'id': '1', 'text': text, 'quoteToken': 'dummy'}
        self.post_event('message', line_user_id, source, replyToken='dummy-reply', message=message)

    def test_valid_signature_returns_200(self):
        self.assertEqual(self.post_raw(b'{"destination": "dummy", "events": []}').status_code, 200)

    def test_invalid_signature_returns_400(self):
        body = b'{"destination": "dummy", "events": []}'
        for signature in ('', 'invalid', 'あ'):
            with self.subTest(signature):
                self.assertEqual(self.post_raw(body, signature).status_code, 400)
        self.assertEqual(self.client.post('/line/webhook', body, content_type='application/json').status_code, 400)

    def test_signature_made_with_empty_secret_is_rejected_when_secret_is_not_set(self):
        body = b'{"destination": "dummy", "events": []}'
        forged = base64.b64encode(hmac.new(b'', body, hashlib.sha256).digest()).decode()
        with override_settings(LINE_CHANNEL_SECRET=''), self.assertLogs('mentalhealth.line_notify', 'WARNING'):
            self.assertEqual(self.post_raw(body, forged).status_code, 400)

    def test_get_is_not_allowed(self):
        self.assertEqual(self.client.get('/line/webhook').status_code, 405)

    def test_follow_replies_with_instructions(self):
        self.post_event('follow', replyToken='dummy-reply', follow={'isUnblocked': False})
        self.assertEqual(self.replies(), [messages.HOW_TO_LINK])

    def test_matching_code_links_teacher_and_can_be_used_only_once(self):
        code = linking.issue_code(self.teacher)
        self.send_text(code.code)

        self.assertEqual(self.linked_user_id(self.teacher), LINE_USER_A)
        self.assertIsNotNone(Teacher.objects.get(pk=self.teacher.pk).line_linked_at)
        self.assertIsNotNone(LineLinkCode.objects.get(pk=code.pk).used_at)
        self.assertEqual(self.replies(), ['架空 一郎先生のアカウントと連携しました'])

        self.send_text(code.code, LINE_USER_B)
        self.assertEqual(self.linked_user_id(self.teacher), LINE_USER_A)
        self.assertEqual(self.replies()[-1], messages.INVALID_CODE)

    def test_full_width_code_is_accepted(self):
        code = linking.issue_code(self.teacher).code
        self.send_text(code.translate({ord('0') + i: ord('０') + i for i in range(10)}) + '\n')
        self.assertEqual(self.linked_user_id(self.teacher), LINE_USER_A)

    def test_expired_code_is_rejected(self):
        code = linking.issue_code(self.teacher)
        LineLinkCode.objects.filter(pk=code.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.send_text(code.code)
        self.assertIsNone(self.linked_user_id(self.teacher))
        self.assertEqual(self.replies(), [messages.INVALID_CODE])

    def test_line_account_of_another_teacher_is_not_linked(self):
        self.link(self.other_teacher, LINE_USER_A)
        self.send_text(linking.issue_code(self.teacher).code)
        self.assertIsNone(self.linked_user_id(self.teacher))
        self.assertEqual(self.linked_user_id(self.other_teacher), LINE_USER_A)
        self.assertEqual(self.replies(), [messages.LINKED_TO_ANOTHER_TEACHER])

    def test_matching_stops_after_repeated_failures_and_resumes_later(self):
        code = linking.issue_code(self.teacher).code
        wrong = f"{(int(code) + 1) % 1000000:06d}"
        for _attempt in range(linking.FAILURE_LIMIT):
            self.send_text(wrong)
        self.send_text(code)
        self.assertIsNone(self.linked_user_id(self.teacher))
        self.assertIn('一時的に止めています', self.replies()[-1])

        # ほかの人は影響を受けない
        other_code = linking.issue_code(self.other_teacher).code
        self.send_text(other_code, LINE_USER_B)
        self.assertEqual(self.linked_user_id(self.other_teacher), LINE_USER_B)

        LineLinkFailure.objects.update(created_at=timezone.now() - linking.FAILURE_WINDOW - timedelta(seconds=1))
        self.send_text(code)
        self.assertEqual(self.linked_user_id(self.teacher), LINE_USER_A)

    def test_unfollow_unlinks_only_that_account(self):
        self.link(self.teacher, LINE_USER_A)
        self.link(self.other_teacher, LINE_USER_B)
        self.post_event('unfollow')
        teacher = Teacher.objects.get(pk=self.teacher.pk)
        self.assertIsNone(teacher.line_user_id)
        self.assertIsNone(teacher.line_linked_at)
        self.assertEqual(self.linked_user_id(self.other_teacher), LINE_USER_B)

    def test_other_messages_and_group_chats_are_ignored(self):
        code = linking.issue_code(self.teacher).code
        self.send_text('こんにちは')
        self.send_text(code + '0')
        self.send_text(code, source={'type': 'group', 'groupId': 'C' + 'c' * 32, 'userId': LINE_USER_A})
        self.assertIsNone(self.linked_user_id(self.teacher))
        self.assertEqual(self.server.requests, [])

    def test_errors_are_logged_and_still_return_200(self):
        with self.assertLogs('mentalhealth.line_notify', 'ERROR'):
            self.assertEqual(self.post_raw(b'not json').status_code, 200)
        with (
            patch('mentalhealth.line_notify.webhook.link_by_code', side_effect=RuntimeError('dummy')),
            self.assertLogs('mentalhealth.line_notify', 'ERROR'),
        ):
            self.send_text('123456')

    def test_link_is_kept_when_reply_fails(self):
        code = linking.issue_code(self.teacher).code
        with (
            override_settings(LINE_API_HOST='http://127.0.0.1:1'),
            self.assertLogs('mentalhealth.line_notify', 'WARNING'),
        ):
            self.send_text(code)
        self.assertEqual(self.linked_user_id(self.teacher), LINE_USER_A)


class LinkCodeTests(LineTestCase):
    def test_new_code_invalidates_previous_code_of_same_teacher_only(self):
        first = linking.issue_code(self.teacher)
        other = linking.issue_code(self.other_teacher)
        second = linking.issue_code(self.teacher)
        self.assertEqual(linking.get_active_code(self.teacher), second)
        self.assertEqual(linking.get_active_code(self.other_teacher), other)
        self.assertIsNotNone(LineLinkCode.objects.get(pk=first.pk).used_at)
        self.assertRegex(second.code, r'^\d{6}$')
        self.assertAlmostEqual(
            second.expires_at - second.created_at, timedelta(minutes=10), delta=timedelta(seconds=5),
        )

    def test_code_in_use_by_another_teacher_is_not_issued(self):
        with patch('mentalhealth.line_notify.linking.secrets.randbelow', side_effect=[7, 7, 8]):
            self.assertEqual(linking.issue_code(self.teacher).code, '000007')
            self.assertEqual(linking.issue_code(self.other_teacher).code, '000008')

    def test_line_user_id_is_unique_in_database(self):
        self.link(self.teacher, LINE_USER_A)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.link(self.other_teacher, LINE_USER_A)

    def test_talk_url(self):
        self.assertEqual(linking.talk_url('123456'), 'https://line.me/R/oaMessage/@dummybot/?123456')
        with override_settings(LINE_BOT_BASIC_ID='dummy bot/?'):
            self.assertEqual(linking.talk_url('123456'), 'https://line.me/R/oaMessage/@dummy%20bot%2F%3F/?123456')


class TeacherPanelTests(LineTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.teacher.user)
        self.inbox_url = reverse('mentalhealth:teacher_inbox')
        self.issue_url = reverse('mentalhealth:line_issue_code')
        self.status_url = reverse('mentalhealth:line_status')
        self.unlink_url = reverse('mentalhealth:line_unlink')

    def test_panel_changes_from_unlinked_to_pending_to_linked_to_unlinked(self):
        self.assertContains(self.client.get(self.inbox_url), '連携する</button>')

        self.assertRedirects(self.client.post(self.issue_url), self.inbox_url + '#line-link')
        code = linking.get_active_code(self.teacher).code
        response = self.client.get(self.inbox_url)
        self.assertContains(response, code)
        self.assertContains(response, '<svg')
        self.assertContains(response, f'https://line.me/R/oaMessage/@dummybot/?{code}')
        self.assertContains(response, 'まで有効')
        self.assertEqual(self.client.get(self.status_url).json(), {'linked': False, 'code_active': True})

        linking.link_by_code(LINE_USER_A, code)
        self.assertEqual(self.client.get(self.status_url).json(), {'linked': True, 'code_active': False})
        response = self.client.get(self.inbox_url)
        self.assertContains(response, '連携済み')
        self.assertNotContains(response, LINE_USER_A)

        self.client.post(self.unlink_url)
        self.assertIsNone(self.linked_user_id(self.teacher))
        self.assertContains(self.client.get(self.inbox_url), '連携する</button>')

    def test_operations_affect_only_logged_in_teacher(self):
        self.link(self.other_teacher, LINE_USER_B)
        self.client.post(self.unlink_url, {'teacher_id': self.other_teacher.pk})
        self.client.post(self.issue_url, {'teacher_id': self.other_teacher.pk})
        self.assertEqual(self.linked_user_id(self.other_teacher), LINE_USER_B)
        self.assertIsNone(linking.get_active_code(self.other_teacher))

    def test_students_and_anonymous_users_cannot_operate(self):
        for url, method in ((self.issue_url, 'post'), (self.unlink_url, 'post'), (self.status_url, 'get')):
            self.client.force_login(User.objects.get_or_create(username='student')[0])
            self.assertEqual(getattr(self.client, method)(url).status_code, 404, url)
            self.client.logout()
            self.assertEqual(getattr(self.client, method)(url).status_code, 302, url)

    def test_state_changing_operations_require_post(self):
        for url in (self.issue_url, self.unlink_url):
            self.assertEqual(self.client.get(url).status_code, 405)

    def test_linked_teacher_cannot_issue_code(self):
        self.link(self.teacher, LINE_USER_A)
        self.client.post(self.issue_url)
        self.assertIsNone(linking.get_active_code(self.teacher))

    def test_panel_is_unavailable_when_settings_are_missing(self):
        for overrides in ({'LINE_CHANNEL_SECRET': ''}, {'LINE_BOT_BASIC_ID': ''}, {'LINE_NOTIFY_ENABLED': False}):
            with self.subTest(overrides), override_settings(**overrides):
                self.assertContains(self.client.get(self.inbox_url), 'LINE連携は利用できません')
                self.client.post(self.issue_url)
                self.assertIsNone(linking.get_active_code(self.teacher))


class NotifyTests(LineTestCase):
    SECRET_TEXT = 'だれにも言えない相談の本文'
    INBOX_URL = 'https://peace.example/soudan/teacher/'

    def setUp(self):
        super().setUp()
        student_user = User.objects.create_user('student-x', 'student-x@example.test', 'dummy-Passw0rd!')
        self.conversation = Conversation.objects.create(
            student=StudentProfile.objects.create(user=student_user), teacher=self.teacher,
        )

    def consult_and_wait(self):
        """相談を送り、別スレッドの LINE 送信が終わるまで待つ。"""
        threads = []

        def capture(*args):
            threads.append(notify_new_consultation(*args))

        with patch('mentalhealth.services.notify_new_consultation', side_effect=capture):
            post_student_message(self.conversation, self.SECRET_TEXT)
        for thread in filter(None, threads):
            thread.join(timeout=10)

    def assert_consultation_and_mail_succeeded(self):
        self.assertTrue(Message.objects.filter(conversation=self.conversation).exists())
        self.assertEqual([message.to for message in mail.outbox], [[self.teacher.email]])

    def test_linked_teacher_gets_fixed_text_and_link_only(self):
        self.link(self.teacher, LINE_USER_A)
        self.consult_and_wait()

        self.assert_consultation_and_mail_succeeded()
        [(path, headers, body)] = self.server.requests
        self.assertEqual(path, '/v2/bot/message/push')
        self.assertEqual(headers['Authorization'], f'Bearer {TOKEN}')
        uuid.UUID(headers['X-Line-Retry-Key'])
        self.assertEqual(body['to'], LINE_USER_A)
        self.assertEqual([message['text'] for message in body['messages']], [
            '【相談通知】新しい相談が届きました。\n内容はこちらから確認してください。\n' + self.INBOX_URL,
        ])
        sent = json.dumps(body, ensure_ascii=False)
        for private in (self.SECRET_TEXT, 'student-x', self.conversation.anonymous_code):
            self.assertNotIn(private, sent)

    def test_unlinked_teacher_gets_mail_only(self):
        self.consult_and_wait()
        self.assert_consultation_and_mail_succeeded()
        self.assertEqual(self.server.requests, [])

    def test_no_notification_after_unlinking(self):
        self.link(self.teacher, LINE_USER_A)
        linking.unlink_line_user(LINE_USER_A)
        self.conversation.refresh_from_db()
        self.consult_and_wait()
        self.assertEqual(self.server.requests, [])

    def test_one_failure_does_not_stop_other_teachers(self):
        self.link(self.teacher, LINE_USER_A)
        self.link(self.other_teacher, LINE_USER_B)
        self.server.failing_users = {LINE_USER_A}
        with self.assertLogs('mentalhealth.line_notify', 'WARNING') as logs:
            notify_new_consultation([self.teacher, self.other_teacher], self.INBOX_URL).join(timeout=10)

        self.assertEqual(self.pushed_to(), [LINE_USER_A, LINE_USER_B])
        retry_keys = {headers['X-Line-Retry-Key'] for _path, headers, _body in self.server.requests}
        self.assertEqual(len(retry_keys), 2)
        self.assertEqual(len(logs.output), 1)
        self.assertIn('HTTP 500', logs.output[0])
        self.assertNotIn(LINE_USER_A, logs.output[0])

    def test_consultation_and_mail_succeed_when_line_fails(self):
        self.link(self.teacher, LINE_USER_A)
        cases = {
            'APIエラー': {},
            'タイムアウト': {'LINE_TIMEOUT_SEC': 0.2},
            '接続できない': {'LINE_API_HOST': 'http://127.0.0.1:1'},
            'トークンに使えない文字': {'LINE_CHANNEL_ACCESS_TOKEN': 'トークン\n'},
        }
        for name, overrides in cases.items():
            with self.subTest(name), override_settings(**overrides):
                mail.outbox.clear()
                Conversation.objects.update(teacher_notified_at=None)
                self.server.failing_users = {LINE_USER_A}
                self.server.is_slow = name == 'タイムアウト'
                with self.assertLogs('mentalhealth.line_notify', 'WARNING') as logs:
                    self.consult_and_wait()
                self.assert_consultation_and_mail_succeeded()
                output = '\n'.join(logs.output)
                for private in (TOKEN, 'トークン', LINE_USER_A):
                    self.assertNotIn(private, output)

    def test_reason_is_logged_when_disabled_or_not_configured(self):
        self.link(self.teacher, LINE_USER_A)
        cases = {
            'LINE_NOTIFY_ENABLED': {'LINE_NOTIFY_ENABLED': False},
            'LINE_CHANNEL_ACCESS_TOKEN': {'LINE_CHANNEL_ACCESS_TOKEN': ''},
        }
        for name, overrides in cases.items():
            with self.subTest(name), override_settings(**overrides):
                mail.outbox.clear()
                Conversation.objects.update(teacher_notified_at=None)
                with self.assertLogs('mentalhealth.line_notify', 'INFO') as logs:
                    self.consult_and_wait()
                self.assert_consultation_and_mail_succeeded()
                self.assertIn(name, logs.output[0])
        self.assertEqual(self.server.requests, [])

    def test_sending_does_not_delay_the_consultation(self):
        self.link(self.teacher, LINE_USER_A)
        self.server.is_slow = True
        started = time.monotonic()
        thread = notify_new_consultation([self.teacher], self.INBOX_URL)
        self.assertLess(time.monotonic() - started, SLOW_SECONDS / 2)
        thread.join(timeout=10)
        self.assertEqual(self.pushed_to(), [LINE_USER_A])

    def test_exception_before_sending_is_not_raised(self):
        self.link(self.teacher, LINE_USER_A)
        with (
            patch('mentalhealth.line_notify.notifier.threading.Thread', side_effect=RuntimeError("can't start")),
            self.assertLogs('mentalhealth.line_notify', 'WARNING'),
        ):
            post_student_message(self.conversation, self.SECRET_TEXT)
        self.assert_consultation_and_mail_succeeded()
