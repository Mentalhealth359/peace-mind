"""言語メニュー（_language_menu.html）で使うテンプレートタグ。"""
from django import template
from django.conf import settings

register = template.Library()


@register.simple_tag
def upcoming_languages() -> list[tuple[str, str]]:
    return settings.UPCOMING_LANGUAGES
