"""
The Prisma migration files never created these six columns (they were added with `prisma db push`), so a database
built only from those files lacks them. Add them when missing; on any other database this does nothing.
"""
from django.db import migrations

COLUMNS = [
    ("test_cases", "expectedResult"),
    ("test_cases", "actualResult"),
    ("test_cases", "statusReasoning"),
    ("test_case_versions", "expectedResult"),
    ("test_case_versions", "actualResult"),
    ("test_case_versions", "statusReasoning"),
]


class Migration(migrations.Migration):
    dependencies = [("db", "0001_initial")]

    operations = [
        migrations.RunSQL(
            sql=[f'ALTER TABLE "{t}" ADD COLUMN IF NOT EXISTS "{c}" TEXT' for t, c in COLUMNS],
            reverse_sql=migrations.RunSQL.noop,
        )
    ]
