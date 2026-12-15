"""Deletes ALL projects (and, by cascade, every feature, BRD version, requirement and test case).
Use it to clear leftover test/demo data:  python manage.py reset_data --yes"""
import sys

from django.core.management.base import BaseCommand

from shared.db.models import Project


class Command(BaseCommand):
    help = __doc__

    def add_arguments(self, p):
        p.add_argument("--yes", action="store_true")

    def handle(self, *args, **o):
        if not o["yes"]:
            self.stderr.write("This permanently deletes ALL projects and test cases. Re-run with --yes to confirm.")
            sys.exit(1)
        n = Project.objects.count()
        Project.objects.all().delete()
        self.stdout.write(f"Deleted {n} project(s) and everything under them.")
