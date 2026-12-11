"""
実在の教員データ（Teacher）を、リポジトリの外に置いた JSON ファイルから登録・更新する管理コマンド。

教員の氏名・メールアドレスは個人情報なので、マイグレーションやソースには書かない。
JSON ファイルはリポジトリの外（例: ~/peace-private/teachers.json）に置き、次のどちらかで指定する。

    python manage.py seed_teachers /path/to/teachers.json
    # または .env に TEACHERS_SEED_FILE=/path/to/teachers.json と書いて
    python manage.py seed_teachers

JSON の形式（email をキーにして、あれば更新・なければ作成する）:
    [
      {"name": "山田 太郎", "email": "yamada@example.ac.jp",
       "department": "〇〇学部", "position": "教授", "degree": "博士（工学）"}
    ]

ログインアカウントの発行は、これまでどおり link_teacher_login で行う。
"""
import json
import os
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.db import transaction

from mentalhealth.models import Teacher

FIELDS = ('name', 'department', 'position', 'degree')


class Command(BaseCommand):
    help = "リポジトリの外の JSON ファイルから教員データ（Teacher）を登録・更新する"

    def add_arguments(self, parser):
        parser.add_argument(
            'file', nargs='?', default=None,
            help='教員データの JSON ファイル（省略時は環境変数 TEACHERS_SEED_FILE）',
        )

    def handle(self, *args, **options):
        raw_path = options['file'] or os.environ.get('TEACHERS_SEED_FILE')
        if not raw_path:
            raise CommandError("JSON ファイルを指定するか、.env に TEACHERS_SEED_FILE を設定してください。")

        path = Path(raw_path).expanduser().resolve()
        repo_root = Path(settings.BASE_DIR).resolve().parent
        if path == repo_root or repo_root in path.parents:
            raise CommandError(
                "教員データのファイルがリポジトリの中にあります。個人情報をコミットしないよう、"
                "リポジトリの外（例: ~/peace-private/teachers.json）に置いてください。"
            )
        if not path.is_file():
            raise CommandError("指定された JSON ファイルが見つかりません。")

        try:
            records = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError) as e:
            raise CommandError(f"JSON ファイルを読み込めませんでした: {e.__class__.__name__}")
        if not isinstance(records, list):
            raise CommandError("JSON の一番外側は配列（[ ... ]）にしてください。")

        created = updated = 0
        with transaction.atomic():
            for i, record in enumerate(records, start=1):
                if not isinstance(record, dict):
                    raise CommandError(f"{i} 件目がオブジェクト（{{ ... }}）ではありません。")
                email = (record.get('email') or '').strip()
                name = (record.get('name') or '').strip()
                try:
                    validate_email(email)
                except ValidationError:
                    raise CommandError(f"{i} 件目の email が正しくありません。")
                if not name:
                    raise CommandError(f"{i} 件目の name が空です。")

                defaults = {field: (record.get(field) or '').strip() for field in FIELDS}
                _, was_created = Teacher.objects.update_or_create(email=email, defaults=defaults)
                if was_created:
                    created += 1
                else:
                    updated += 1

        # メールアドレスなどの個人情報は画面（ログ）に出さず、件数だけを表示する
        self.stdout.write(self.style.SUCCESS(f"OK: 教員データを登録しました（新規 {created} 件・更新 {updated} 件）。"))
