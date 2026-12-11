"""
ASGI config for peace project.

It exposes the ASGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/5.2/howto/deployment/asgi/
"""

import os

from django.core.asgi import get_asgi_application

from mentalhealth.mailer import validate_mail_settings

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'peace.settings')

application = get_asgi_application()

# メールの設定が足りないまま起動すると、通知もパスワード再設定も届かないので、ここで止める
validate_mail_settings()
