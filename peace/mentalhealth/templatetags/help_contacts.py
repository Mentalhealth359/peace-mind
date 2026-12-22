"""
相談先の電話番号を、help_contacts.json から読み込むテンプレートタグ。

番号を書くのは help_contacts.json だけにする。画面も、AIへの指示（aichat/system-prompt.js）もそこから読むので、
番号が変わったときに片方だけ古いまま残ることがない。公式サイトで定期的に確かめること（2026-12-18 に確認）。
  よりそいホットライン        https://www.since2011.net/yorisoi/
  同・外国語ライン（2番）      https://www.since2011.net/yorisoi/n2/  毎日10〜22時。24時間ではない
  TELL Lifeline（英語）       https://telljp.com/tell-hours/

使い方: {% load help_contacts %}{% help_contacts as contacts %}
        <a href="tel:{{ contacts.yorisoi|cut:'-' }}">{{ contacts.yorisoi }}</a>
"""
import json
from pathlib import Path

from django import template

register = template.Library()

CONTACTS: dict[str, str] = json.loads(
    (Path(__file__).resolve().parent.parent / 'help_contacts.json').read_text(encoding='utf-8')
)


@register.simple_tag
def help_contacts() -> dict[str, str]:
    return CONTACTS
