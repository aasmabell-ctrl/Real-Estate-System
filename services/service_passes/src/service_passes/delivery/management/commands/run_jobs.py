from uuid import UUID

from django.core.management.base import BaseCommand, CommandError

from ...events import Conflict
from ...jobs import retry_failed, run_one
from ...models import Job


class Command(BaseCommand):
    help = "Process due jobs for one local kind or list its failed job IDs."

    def add_arguments(self, parser):
        parser.add_argument("kind")
        parser.add_argument("--limit", type=int, default=50)
        modes = parser.add_mutually_exclusive_group()
        modes.add_argument("--failed", action="store_true")
        modes.add_argument("--retry", type=UUID)
        parser.add_argument("--actor", type=UUID)

    def handle(self, kind, limit, failed, retry, actor, **options):
        if retry:
            try:
                retry_failed(retry, actor, kind=kind)
            except (Job.DoesNotExist, Conflict, PermissionError) as error:
                raise CommandError("Retry denied or unavailable") from error
            return
        if actor:
            raise CommandError("--actor requires --retry")
        if not 1 <= limit <= 1000:
            raise CommandError("Limit must be 1–1000")
        if failed:
            for job in Job.objects.filter(kind=kind, status="failed").order_by(
                "created_at"
            )[:limit]:
                self.stdout.write(f"{job.pk} {job.attempts} {job.last_error}")
            return
        try:
            for _ in range(limit):
                if not run_one(kind):
                    break
        except ValueError as error:
            raise CommandError(str(error)) from error
