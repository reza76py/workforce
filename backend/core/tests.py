import datetime
from unittest import mock

from django.test import TestCase

from .models import Aisle, Department, Employee
from .planning import staff_departments_by_cage

DAY = datetime.date(2026, 12, 8)


def cage(cage_id, aisle, staff_name):
    """A running cage as fetch_running_cages() returns it."""
    return {'cage_id': cage_id, 'code': f'C{cage_id}', 'aisle': aisle, 'staff_name': staff_name}


class RunnerPinningTests(TestCase):
    """staff_departments_by_cage pins rostered staff who are running a cage in RF to that
    cage's department; everyone else is allocated by workload around them."""

    def setUp(self):
        self.builders = Department.objects.create(name='Builders', base_staff=1, color='#4f8cff')
        self.tools = Department.objects.create(name='Tools', base_staff=1, color='#ff4d8b')
        Aisle.objects.create(name='1', department=self.builders, demand_level='medium')
        Aisle.objects.create(name='2', department=self.tools, demand_level='medium')
        for n in range(1, 9):
            Employee.objects.create(name=f'TM{n}', experience_level='medium', work_day=DAY, active=True)
        Employee.objects.create(name='Offday', experience_level='medium',
                                work_day=DAY + datetime.timedelta(days=1), active=True)

    def staffing(self, running):
        # 300 vs 100 cage minutes: 8 people -> Builders 6, Tools 2.
        with mock.patch('core.planning.fetch_cage_minutes_by_aisle', return_value={'1': 300, '2': 100}), \
                mock.patch('core.planning.fetch_running_cages', return_value=running):
            return staff_departments_by_cage(DAY)

    @staticmethod
    def names(result):
        return {d['department']: [p['name'] for p in d['people']] for d in result['departments']}

    def test_baseline_without_runners(self):
        self.assertEqual(self.names(self.staffing([])), {
            'Builders': ['TM1', 'TM2', 'TM3', 'TM4', 'TM5', 'TM6'],
            'Tools': ['TM7', 'TM8'],
        })

    def test_runner_pinned_to_actual_department_and_swap(self):
        # TM2 is planned for Builders but is actually running a Tools cage.
        result = self.staffing([cage(1, '2', 'tm2 ')])  # case/spacing ignored
        names = self.names(result)
        self.assertEqual(names['Tools'], ['TM2', 'TM8'])  # TM2 pinned; Tools still 2
        self.assertEqual(names['Builders'], ['TM1', 'TM3', 'TM4', 'TM5', 'TM6', 'TM7'])  # TM7 falls back
        self.assertNotIn('TM2', names['Builders'])
        self.assertEqual(result['unassigned'], [])
        self.assertEqual(result['running_cages'][0]['employee_name'], 'TM2')

    def test_unmatched_runners_do_not_disturb_allocation(self):
        baseline = self.names(self.staffing([]))
        running = [
            cage(1, '2', None),         # started without a name
            cage(2, '2', 'no name'),    # RF's placeholder
            cage(3, '1', 'Nobody'),     # unknown
            cage(4, '2', 'Offday'),     # not rostered today
            cage(5, '9', 'TM1'),        # aisle not mapped to a department
        ]
        result = self.staffing(running)
        self.assertEqual(self.names(result), baseline)
        self.assertEqual([c['employee_id'] for c in result['running_cages'][:4]], [None] * 4)

    def test_runners_overfilling_a_department_keep_total(self):
        # Tools' share is 2 but three people are running Tools cages.
        result = self.staffing([cage(1, '2', 'TM1'), cage(2, '2', 'TM2'), cage(3, '2', 'TM3')])
        names = self.names(result)
        self.assertEqual(names['Tools'], ['TM1', 'TM2', 'TM3'])
        self.assertEqual(names['Builders'], ['TM4', 'TM5', 'TM6', 'TM7', 'TM8'])
        self.assertEqual(sum(len(v) for v in names.values()) + len(result['unassigned']), 8)

    def test_person_on_two_cages_is_placed_once(self):
        names = self.names(self.staffing([cage(1, '2', 'TM2'), cage(2, '1', 'TM2')]))
        self.assertEqual(sum(n.count('TM2') for n in names.values()), 1)
        self.assertIn('TM2', names['Tools'])

    def test_response_shape_unchanged(self):
        result = self.staffing([cage(1, '2', 'TM2')])
        self.assertEqual(set(result), {'date', 'status', 'message', 'total_cage_minutes', 'departments',
                                       'unassigned', 'running_cages', 'running_available'})
        self.assertEqual(set(result['departments'][0]),
                         {'department_id', 'department', 'color', 'cage_minutes', 'people'})
        self.assertEqual(set(result['departments'][0]['people'][0]), {'id', 'name'})
