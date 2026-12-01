import datetime

from django.core.management.base import BaseCommand, CommandError

from core import scheduler


class Command(BaseCommand):
    help = ('Run the scheduler\'s jobs right now, exactly as the scheduler would '
            '(same wrapper and logging), to check they work.')

    def add_arguments(self, parser):
        parser.add_argument('job', nargs='?', choices=['forecast', 'actuals', 'all'], default='all',
                            help='forecast = the 06:00 job, actuals = the hourly job, all = both (default)')
        parser.add_argument('--date', help='YYYY-MM-DD (default: today in Australia/Brisbane)')

    def handle(self, *args, **options):
        try:
            date = datetime.date.fromisoformat(options['date']) if options['date'] else None
        except ValueError as exc:
            raise CommandError('date must be YYYY-MM-DD.') from exc

        names = ['forecast', 'actuals'] if options['job'] == 'all' else [options['job']]
        failed = False
        for name in names:
            result = scheduler.JOBS[name](date)
            if result is None:
                failed = True
                self.stdout.write(self.style.ERROR(f'{name}: crashed (see the log above); the scheduler would carry on.'))
                continue
            style = self.style.SUCCESS if result['status'] == 'ok' else self.style.WARNING
            self.stdout.write(style(f"{name} for {result['date']}: {scheduler._summary(result)}"))
        if failed:
            raise CommandError('At least one job raised an error.')
