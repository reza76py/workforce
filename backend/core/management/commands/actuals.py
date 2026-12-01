import datetime

from django.core.management.base import BaseCommand, CommandError

from core.planning import capture_actuals


class Command(BaseCommand):
    help = 'Capture actual cage-finish times from the refeeding app and store them next to the forecasts.'

    def add_arguments(self, parser):
        parser.add_argument('--date', help='YYYY-MM-DD (default: today)')

    def handle(self, *args, **options):
        try:
            date = datetime.date.fromisoformat(options['date']) if options['date'] else datetime.date.today()
        except ValueError as exc:
            raise CommandError('date must be YYYY-MM-DD.') from exc

        result = capture_actuals(date)
        ok = result['saved']
        style = self.style.SUCCESS if ok else self.style.WARNING
        self.stdout.write(style(
            f"Actuals for {result['date']}: {'saved' if ok else 'NOT saved'} (status {result['status']})"
            + (f" - {result['message']}" if result['message'] else '')
        ))
        if result['unmatched_aisles']:
            self.stdout.write(f"  Finished cages in unassigned aisles (ignored): {', '.join(result['unmatched_aisles'])}")
        if not result['departments']:
            return

        width = max([len(d['department']) for d in result['departments']] + [10])
        self.stdout.write(f"  {'Department':<{width}}  {'Cages':>5}  {'Forecast':>8}  {'Actual':>6}  Gap")
        for d in result['departments']:
            gap = d['gap_minutes']
            gap_text = '-' if gap is None else ('on time' if gap == 0 else f"{gap:+d} min {'over' if gap > 0 else 'under'}")
            note = '  (new row, no forecast)' if d['created_row'] else ''
            self.stdout.write(
                f"  {d['department']:<{width}}  {d['cages_finished']:>5}  {d['forecast_finish'] or '-':>8}  "
                f"{d['actual_finish']:>6}  {gap_text}{note}"
            )
