import datetime

from django.core.management.base import BaseCommand, CommandError

from core.planning import build_forecasts


class Command(BaseCommand):
    help = 'Build and save cage-finish forecasts per department, then print them.'

    def add_arguments(self, parser):
        parser.add_argument('--date', help='YYYY-MM-DD (default: today)')

    def handle(self, *args, **options):
        try:
            date = datetime.date.fromisoformat(options['date']) if options['date'] else datetime.date.today()
        except ValueError as exc:
            raise CommandError('date must be YYYY-MM-DD.') from exc

        result = build_forecasts(date)
        ok = result['saved']
        style = self.style.SUCCESS if ok else self.style.WARNING
        self.stdout.write(style(
            f"Forecast for {result['date']}: {'saved' if ok else 'NOT saved'} (status {result['status']})"
            + (f" - {result['message']}" if result['message'] else '')
        ))
        if not result['departments']:
            return

        width = max([len(d['department']) for d in result['departments']] + [10])
        self.stdout.write(f"  {'Department':<{width}}  {'Cage min':>8}  {'People':>6}  {'Earliest start':>14}  "
                          f"{'Forecast finish':>15}  Note")
        for d in result['departments']:
            self.stdout.write(
                f"  {d['department']:<{width}}  {d['cage_minutes']:>8}  {d['people_assigned']:>6}  "
                f"{d['earliest_start'] or '-':>14}  {d['forecast_finish'] or '-':>15}  {d['note']}"
            )
