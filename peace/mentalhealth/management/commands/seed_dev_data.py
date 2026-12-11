"""
開発用のダミーデータを投入する管理コマンド（開発環境専用。DEBUG=False では動かない）。

空の DB から開発環境を作る手順:
    python manage.py migrate
    python manage.py createsuperuser        # 自分用の管理者
    python manage.py seed_dev_data          # ダミーのアカウントと相談データ

作るもの（メールアドレスはすべて example.test のダミー。実在の人・相談内容は使わない）:
    学生     student1@example.test / student2@example.test
    教員     teacher1@example.test / teacher2@example.test（受信箱にログインできる）
    スタッフ counselor@example.test（管理画面と本人特定ができる。superuser ではない）
    相談     上の学生と教員のあいだの、架空の相談スレッドとメッセージ

パスワードは --password で指定する。省略するとランダムに作って最後に1回だけ表示する。
何度実行してもよい（アカウントは作り直さず、パスワードだけ設定し直す）。
"""
import secrets

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from mentalhealth.models import Conversation, Message, StudentProfile, Teacher

DUMMY_DOMAIN = 'example.test'

TEACHERS = [
    {'username': 'teacher1', 'name': '架空 一郎', 'department': 'ダミー学部 テスト学科', 'position': '教授'},
    {'username': 'teacher2', 'name': '架空 花子', 'department': 'ダミー学部 サンプル学科', 'position': '准教授'},
]

STUDENTS = [
    {'username': 'student1', 'real_name': 'テスト 学生A', 'student_number': 'DUMMY-0001'},
    {'username': 'student2', 'real_name': 'テスト 学生B', 'student_number': 'DUMMY-0002'},
]

STAFF_USERNAME = 'counselor'

# (学生, 教員, [(送信者, 本文), ...]) — すべて架空の内容
CONVERSATIONS = [
    ('student1', 'teacher1', [
        (Message.SENDER_STUDENT, '（ダミー）最近、課題が重なって眠れない日が続いています。'),
        (Message.SENDER_TEACHER, '（ダミー）話してくれてありがとう。どの課題がいちばん負担になっていますか？'),
        (Message.SENDER_STUDENT, '（ダミー）レポートが2つ同じ週に締め切りです。'),
    ]),
    ('student2', 'teacher2', [
        (Message.SENDER_STUDENT, '（ダミー）授業についていけるか不安です。'),
        (Message.SENDER_TEACHER, '（ダミー）一緒に整理してみましょう。どの授業が気になりますか？'),
    ]),
    ('student1', 'teacher2', [
        (Message.SENDER_STUDENT, '（ダミー）サークルの人間関係で少し悩んでいます。'),
    ]),
]


def dummy_email(username):
    return f'{username}@{DUMMY_DOMAIN}'


class Command(BaseCommand):
    help = "開発用のダミーアカウント（学生・教員・スタッフ）と架空の相談データを投入する（開発環境専用）"

    def add_arguments(self, parser):
        parser.add_argument('--password', default=None, help='全ダミーアカウント共通のパスワード（省略時はランダム）')

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("このコマンドは開発環境（DEBUG=True）専用です。本番の DB には実行しないでください。")

        password = options['password'] or secrets.token_urlsafe(12)
        User = get_user_model()

        with transaction.atomic():
            def ensure_user(username, **extra):
                email = dummy_email(username)
                if User.objects.filter(email__iexact=email).exclude(username=username).exists():
                    raise CommandError(f"{email} を別のユーザーが使っています。先にそのユーザーを確認してください。")
                user, _ = User.objects.get_or_create(username=username, defaults={'email': email})
                user.email = email
                for key, value in extra.items():
                    setattr(user, key, value)
                user.set_password(password)
                user.save()
                return user

            teachers = {}
            for t in TEACHERS:
                user = ensure_user(t['username'])
                teacher, _ = Teacher.objects.update_or_create(
                    email=dummy_email(t['username']),
                    defaults={'name': t['name'], 'department': t['department'], 'position': t['position'], 'user': user},
                )
                teachers[t['username']] = teacher

            students = {}
            for s in STUDENTS:
                user = ensure_user(s['username'])
                profile, _ = StudentProfile.objects.get_or_create(user=user)
                profile.real_name = s['real_name']
                profile.real_email = dummy_email(s['username'])
                profile.student_number = s['student_number']
                profile.save()
                students[s['username']] = profile

            staff = ensure_user(STAFF_USERNAME, is_staff=True)
            staff.user_permissions.add(Permission.objects.get(
                content_type__app_label='mentalhealth', codename='reveal_identity',
            ))

            for student_key, teacher_key, messages in CONVERSATIONS:
                conversation, created = Conversation.objects.get_or_create(
                    student=students[student_key], teacher=teachers[teacher_key],
                )
                if not created:
                    continue  # 2回目以降はメッセージを増やさない
                last = None
                for role, content in messages:
                    # 通知メールを送らないよう、services ではなく直接作る
                    last = Message.objects.create(conversation=conversation, sender_role=role, content=content)
                if last:
                    conversation.last_message_at = last.timestamp
                    conversation.save(update_fields=['last_message_at'])

        self.stdout.write(self.style.SUCCESS("OK: 開発用のダミーデータを投入しました。"))
        self.stdout.write("  学生    : " + ", ".join(dummy_email(s['username']) for s in STUDENTS))
        self.stdout.write("  教員    : " + ", ".join(dummy_email(t['username']) for t in TEACHERS))
        self.stdout.write(f"  スタッフ: {dummy_email(STAFF_USERNAME)}（/admin/ はユーザー名 {STAFF_USERNAME} でログイン）")
        if not options['password']:
            self.stdout.write(self.style.WARNING(f"  共通パスワード（今回だけ表示）: {password}"))
