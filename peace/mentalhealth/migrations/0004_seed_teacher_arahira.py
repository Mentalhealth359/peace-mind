from django.db import migrations

# 以前はここで実在の教員データを登録していたが、個人情報をリポジトリに残さないため何もしない処理にした。
# 既にこのマイグレーションを適用済みの DB では、登録済みの教員データはそのまま残る（消さない）。
# 教員データの投入は、リポジトリの外のファイルを読む管理コマンドで行う:
#     python manage.py seed_teachers <JSONファイル>
# マイグレーション名・依存関係は変えていないので、適用済みの DB でも整合性は崩れない。


class Migration(migrations.Migration):

    dependencies = [
        ('mentalhealth', '0003_teacher_degree_teacher_position'),
    ]

    operations = [
        migrations.RunPython(migrations.RunPython.noop, migrations.RunPython.noop),
    ]
