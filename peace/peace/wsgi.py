"""
WSGI config for peace project.

It exposes the WSGI callable as a module-level variable named ``application``.

For more information on this file, see
https://docs.djangoproject.com/en/5.2/howto/deployment/wsgi/
"""

import os

from django.core.wsgi import get_wsgi_application

from mentalhealth.mailer import validate_mail_settings

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'peace.settings')

application = get_wsgi_application()

# メールの設定が足りないまま起動すると、通知もパスワード再設定も届かないので、ここで止める
validate_mail_settings()
