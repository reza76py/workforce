import datetime
import json

from django.core.management.base import BaseCommand, CommandError

from core.planning import distribute_people_by_cage


class Command(BaseCommand):
    help = 'Split N people across departments in proportion to live waiting cage minutes.'

    def add_arguments(self, parser):
        parser.add_argument('people', type=int, help='Number of available people')
        parser.add_argument('--date', help='YYYY-MM-DD (default: today)')

    def handle(self, *args, **options):
        if options['people'] < 0:
            raise CommandError('people must be 0 or more.')
        try:
            date = datetime.date.fromisoformat(options['date']) if options['date'] else datetime.date.today()
        except ValueError as exc:
            raise CommandError('date must be YYYY-MM-DD.') from exc

        result = distribute_people_by_cage(options['people'], date)

        style = self.style.SUCCESS if result['status'] == 'ok' else self.style.WARNING
        self.stdout.write(style(f"Status: {result['status']}" + (f" - {result['message']}" if result['message'] else '')))
        self.stdout.write(f"Date {result['date']}, {result['available_people']} people available\n")
        width = max([len(d['department']) for d in result['departments']] + [10])
        self.stdout.write(f"  {'Department':<{width}}  {'Cage min':>8}  {'People':>6}")
        for row in result['departments']:
            self.stdout.write(f"  {row['department']:<{width}}  {row['cage_minutes']:>8}  {row['people']:>6}")
        self.stdout.write(f"  {'Total':<{width}}  {result['total_cage_minutes']:>8}  {result['assigned_people']:>6}")
        if result['unmatched_aisles']:
            self.stdout.write(self.style.WARNING(
                f"Feeding aisles with no Aisle row (not counted): {json.dumps(result['unmatched_aisles'])}"))
        self.stdout.write(json.dumps(result))
