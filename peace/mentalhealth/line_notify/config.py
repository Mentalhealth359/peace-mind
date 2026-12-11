"""LINE の設定（.env → settings.py）がそろっているかを確認する。足りなくてもアプリの起動は止めない。"""
from django.conf import settings

LINKING_SETTINGS = ('LINE_CHANNEL_ACCESS_TOKEN', 'LINE_CHANNEL_SECRET', 'LINE_BOT_BASIC_ID')


def missing_settings(names: tuple[str, ...] = LINKING_SETTINGS) -> list[str]:
    return [name for name in names if not getattr(settings, name, '')]


def notify_blocked_reason() -> str | None:
    """通知を送れない理由を返す。送れるなら None。"""
    if not settings.LINE_NOTIFY_ENABLED:
        return 'LINE_NOTIFY_ENABLED=false のため'
    missing = missing_settings(('LINE_CHANNEL_ACCESS_TOKEN',))
    if missing:
        return f"環境変数 {', '.join(missing)} が設定されていないため"
    return None


def is_linking_available() -> bool:
    """先生が新しく連携できる状態か。通知を止めている間は、連携しても届かないので受け付けない。"""
    return settings.LINE_NOTIFY_ENABLED and not missing_settings()
