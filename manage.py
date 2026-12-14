#!/usr/bin/env python
"""Django's command-line utility for administrative tasks."""
import os
import sys


def main():
    """Run administrative tasks."""
    modulo = "gestion_procesos.config.production"
    if sys.argv[1:2] == ["test"]:
        modulo = "gestion_procesos.test_settings"
    elif "--deploy" not in sys.argv and "DJANGO_SETTINGS_MODULE" not in os.environ:
        from decouple import config
        if config("DEBUG", default=False, cast=bool):
            modulo = "gestion_procesos.config.development"
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", modulo)
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == '__main__':
    main()
