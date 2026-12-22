import unittest

from form_task import EXPECTED
from form_workflow import choose_goal, goal_satisfied, validate_type_target, goal_schema


class FormWorkflowTest(unittest.TestCase):
    def state(self, **kwargs):
        state = {'values': {}, 'menu_open': False, 'submission': {'submitted': False, 'values': {}}}
        state.update(kwargs)
        return state

    def test_fields_advance_only_after_values_match(self):
        values = {}
        for field in ('name', 'email', 'notes'):
            goal = choose_goal(self.state(values=values), EXPECTED)
            self.assertEqual(goal['field'], field)
            self.assertEqual(goal['action'], 'type')
            values[field] = EXPECTED[field]
        self.assertEqual(choose_goal(self.state(values=values), EXPECTED)['stage'], 'open_category')

    def test_recorded_step11_requires_notes_then_submit(self):
        values = dict(EXPECTED, notes='')
        self.assertEqual(choose_goal(self.state(values=values), EXPECTED)['field'], 'notes')
        values['notes'] = EXPECTED['notes']
        self.assertEqual(choose_goal(self.state(values=values), EXPECTED)['stage'], 'submit')

    def test_notes_cannot_overwrite_name(self):
        goal = choose_goal(self.state(values=dict(EXPECTED, notes='')), EXPECTED)
        with self.assertRaisesRegex(ValueError, 'Wrong field'):
            validate_type_target(goal, 'name')
        validate_type_target(goal, 'notes')

    def test_open_menu_targets_option_row_and_close_is_not_selection_success(self):
        state = self.state(values=dict(EXPECTED, category=''), menu_open=True)
        goal = choose_goal(state, EXPECTED)
        self.assertEqual(goal['stage'], 'choose_category')
        state['menu_open'] = False
        self.assertFalse(goal_satisfied(goal, state, EXPECTED))
        state['values']['category'] = EXPECTED['category']
        self.assertTrue(goal_satisfied(goal, state, EXPECTED))

    def test_menu_is_closed_before_typing_into_hidden_fields(self):
        goal = choose_goal(self.state(values=dict(EXPECTED, notes=''), menu_open=True), EXPECTED)
        self.assertEqual(goal['stage'], 'close_category')

    def test_filled_but_unsubmitted_is_not_complete(self):
        state = self.state(values=dict(EXPECTED))
        self.assertEqual(choose_goal(state, EXPECTED)['stage'], 'submit')
        state['submission'] = {'submitted': True, 'values': dict(EXPECTED)}
        self.assertEqual(choose_goal(state, EXPECTED)['stage'], 'complete')

    def test_schema_restricts_notes_action_and_value(self):
        goal = choose_goal(self.state(values=dict(EXPECTED, notes='')), EXPECTED)
        for recovery in (False, True):
            schema = goal_schema(goal, recovery)
            self.assertEqual(schema['properties']['action']['enum'], ['type'])
            self.assertEqual(schema['properties']['text']['enum'], [EXPECTED['notes']])


if __name__ == '__main__':
    unittest.main()
