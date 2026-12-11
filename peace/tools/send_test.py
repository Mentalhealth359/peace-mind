"""
LINE 通知の設定確認とテスト送信。

使い方（peace/ フォルダで実行）:
    python tools/send_test.py --check
        .env の LINE 設定がそろっているかと、連携済みの先生の人数を表示する（値そのものは表示しない）
    python tools/send_test.py --teacher <先生のIDかメールアドレス> --url <チャットURL>
        その先生の LINE に、本番と同じ文面で1通だけ送る
"""
import argparse
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'peace.settings')

import django

django.setup()

from django.conf import settings

from mentalhealth.line_notify.client import describe_error, push_text
from mentalhealth.line_notify.config import (
    LINKING_SETTINGS,
    missing_settings,
    notify_blocked_reason,
)
from mentalhealth.line_notify.messages import NEW_CONSULTATION
from mentalhealth.models import Teacher


def print_check() -> int:
    missing = missing_settings()
    print(f"LINE_NOTIFY_ENABLED: {'true' if settings.LINE_NOTIFY_ENABLED else 'false（通知は送られません）'}")
    for name in LINKING_SETTINGS:
        print(f"{name}: {'未設定' if name in missing else '設定済み'}")
    print(f"LINE_TIMEOUT_SEC: {settings.LINE_TIMEOUT_SEC:g}")
    linked = Teacher.objects.filter(line_user_id__isnull=False).count()
    print(f"連携済みの先生: {linked}人（全{Teacher.objects.count()}人）")
    return 1 if missing or not settings.LINE_NOTIFY_ENABLED else 0


def find_teacher(key: str) -> Teacher:
    lookup = {'pk': int(key)} if key.isdecimal() else {'email__iexact': key}
    teachers = list(Teacher.objects.filter(**lookup)[:2])
    if len(teachers) != 1:
        sys.exit(f"[エラー] 先生を1人に決められません（{'該当なし' if not teachers else '複数が該当'}）: {key}")
    return teachers[0]


def send_test(key: str, url: str) -> int:
    reason = notify_blocked_reason()
    if reason:
        sys.exit(f"[エラー] {reason}、送信できません。")
    teacher = find_teacher(key)
    if not teacher.line_user_id:
        sys.exit(f"[エラー] {teacher.name} 先生は LINE と連携していません。先生の画面から連携してください。")
    try:
        push_text(teacher.line_user_id, NEW_CONSULTATION.format(url=url))
    except Exception as error:
        sys.exit(f"[エラー] 送信できませんでした: {describe_error(error)}")
    print(f"{teacher.name} 先生の LINE に送信しました。")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="LINE 通知の設定確認とテスト送信")
    parser.add_argument('--check', action='store_true', help='設定と、連携済みの先生の人数を表示する')
    parser.add_argument('--teacher', help='送り先の先生（ID かメールアドレス）')
    parser.add_argument('--url', help='通知に載せるチャットURL')
    args = parser.parse_args()
    if args.check:
        return print_check()
    if not args.teacher or not args.url:
        parser.error('--check か、--teacher と --url の両方を指定してください')
    return send_test(args.teacher, args.url)


if __name__ == '__main__':
    sys.exit(main())
