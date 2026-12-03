"""
Custom runserver: makes a daily database backup before the server starts.
Owner: Allan
"""

from django.core.management.commands.runserver import Command as RunserverCommand


class Command(RunserverCommand):
    def inner_run(self, *args, **options):
        self._daily_backup()
        super().inner_run(*args, **options)

    def _daily_backup(self):
        try:
            from core.services import daily_backup_if_needed
            path = daily_backup_if_needed()
            if path:
                self.stdout.write(
                    self.style.SUCCESS(f"Daily backup created: {path.name}")
                )
        except Exception as e:
            # Never block the server from starting over a backup failure
            self.stdout.write(self.style.WARNING(f"Auto-backup skipped: {e}"))