#!/usr/bin/env python
"""Django entry point. Run from backend/: `python manage.py runserver 4000`, `python manage.py migrate --fake-initial`."""
import os
import sys


def main() -> None:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "epigee.settings")
    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
