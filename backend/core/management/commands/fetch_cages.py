import json

from django.core.management.base import BaseCommand, CommandError

from core.refeeding import RefeedingError, fetch_cage_minutes_by_aisle


class Command(BaseCommand):
    help = 'Fetch unfinished cages from the refeeding app and print waiting cage minutes per aisle.'

    def handle(self, *args, **options):
        try:
            result = fetch_cage_minutes_by_aisle()
        except RefeedingError as exc:
            raise CommandError(str(exc)) from exc

        if not result:
            self.stdout.write('No unfinished cages found.')
            return

        def sort_key(item):
            aisle = item[0]
            return (0, int(aisle), '') if aisle.isdigit() else (1, 0, aisle)

        self.stdout.write(self.style.SUCCESS(f'Waiting cage minutes in {len(result)} aisle(s):'))
        for aisle, minutes in sorted(result.items(), key=sort_key):
            self.stdout.write(f'  Aisle {aisle:>4}: {minutes} min')
        self.stdout.write(f'Total: {sum(result.values())} min')
        self.stdout.write(json.dumps(result))
