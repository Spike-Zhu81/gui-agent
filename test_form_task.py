import unittest

from form_task import (EXPECTED, evaluate_submission, needs_recovery,
                       repeat_without_change, build_prompt, accepts_text,
                       action_schema, retry_field)


class FormTaskTest(unittest.TestCase):
    def test_all_fields_and_real_submission_required(self):
        self.assertTrue(evaluate_submission({'submitted': True, 'values': dict(EXPECTED)})['success'])
        for flag in (False, 1, 'true', None):
            self.assertFalse(evaluate_submission({'submitted': flag, 'values': dict(EXPECTED)})['success'])

    def test_each_incorrect_field_fails_independently(self):
        for field in EXPECTED:
            with self.subTest(field=field):
                values = dict(EXPECTED)
                values[field] = 'wrong'
                result = evaluate_submission({'submitted': True, 'values': values})
                self.assertFalse(result['success'])
                self.assertEqual([k for k, match in result['checks'].items() if not match], [field])

    def test_missing_and_malformed_snapshots_fail(self):
        for state in (None, [], {}, {'submitted': True}, {'submitted': True, 'values': None}):
            self.assertFalse(evaluate_submission(state)['success'])

    def test_open_dropdown_is_progress_not_failure(self):
        self.assertFalse(needs_recovery([{'action': {'action': 'click'},
                                         'visual_changed': True, 'verified_success': False}]))

    def test_no_change_and_action_errors_trigger_recovery(self):
        self.assertTrue(needs_recovery([{'visual_changed': False}]))
        self.assertTrue(needs_recovery([{'error': 'Text input was not focused'}]))
        self.assertFalse(needs_recovery([]))

    def test_recovery_returns_to_normal_after_visible_progress(self):
        self.assertFalse(needs_recovery([{'planning_mode': 'relocalize', 'visual_changed': True}]))

    def test_identical_no_change_action_is_rejected_but_menu_toggle_allowed(self):
        action = {'action': 'click', 'x': 300, 'y': 400, 'text': ''}
        history = [{'action': action, 'visual_changed': False}]
        self.assertTrue(repeat_without_change(action, history))
        history[-1]['visual_changed'] = True
        self.assertFalse(repeat_without_change(action, history))

    def test_prompt_does_not_expose_evaluator_values_or_page_geometry(self):
        history = [{'action': {'action': 'click', 'x': 20, 'y': 30, 'text': ''},
                    'evaluation': {'actual': 'PRIVATE_DOM_SENTINEL'},
                    'target_rect': 'GEOMETRY_SENTINEL', 'visual_changed': True}]
        prompt = build_prompt((1076, 661), history, False)
        self.assertNotIn('PRIVATE_DOM_SENTINEL', prompt)
        self.assertNotIn('GEOMETRY_SENTINEL', prompt)
        for value in EXPECTED.values():
            self.assertIn(value, prompt)

    def test_typing_guard_rejects_nontext_and_readonly_controls(self):
        self.assertTrue(accepts_text('input', 'email', False, False))
        self.assertTrue(accepts_text('textarea', '', False, False))
        for args in [('body', '', False, False), ('button', '', False, False),
                     ('input', 'checkbox', False, False), ('input', 'text', True, False),
                     ('textarea', '', False, True)]:
            self.assertFalse(accepts_text(*args))

    def test_two_complete_visual_cycles_trigger_recovery(self):
        history = []
        for before, after in [('A', 'B'), ('B', 'A'), ('A', 'B'), ('B', 'A')]:
            history.append({'action': {'action': 'click'}, 'executed': True,
                            'visual_changed': True, 'before_sha256': before, 'after_sha256': after})
        self.assertFalse(needs_recovery(history[:2]))
        self.assertTrue(needs_recovery(history))
        history.append({'action': {'action': 'click'}, 'executed': True,
                        'visual_changed': True, 'before_sha256': 'A', 'after_sha256': 'B'})
        self.assertTrue(needs_recovery(history))
        history.append({'action': {'action': 'click'}, 'executed': True,
                        'visual_changed': True, 'before_sha256': 'B', 'after_sha256': 'C'})
        self.assertFalse(needs_recovery(history))

    def test_recovery_prompt_keeps_failed_email_target(self):
        history = [{'action': {'action': 'type', 'x': 496, 'y': 250, 'text': EXPECTED['email']},
                    'error': 'Click did not focus an editable text field',
                    'feedback': 'Click did not focus an editable text field', 'executed': False}]
        prompt = build_prompt((1076, 661), history, True)
        self.assertIn('RETRY FIELD: email', prompt)
        self.assertIn('The next action must be type', prompt)
        self.assertNotIn('496', prompt)

    def test_retry_schema_constrains_action_and_text_without_mutating_normal_schema(self):
        from recovery import BOX_SCHEMA
        from demo_agent import SCHEMA
        history = [{'action': {'action': 'type', 'text': EXPECTED['email']},
                    'error': 'not focused', 'executed': False}]
        schema = action_schema(history, True)
        self.assertEqual(schema['properties']['action']['enum'], ['type'])
        self.assertEqual(schema['properties']['text']['enum'], [EXPECTED['email']])
        self.assertEqual(action_schema([], False), SCHEMA)
        self.assertIn('click', BOX_SCHEMA['properties']['action']['enum'])

    def test_field_retry_survives_invalid_output_and_clears_after_execution(self):
        history = [{'retry_field': 'email', 'error': 'invalid JSON', 'executed': False}]
        self.assertEqual(retry_field(history), 'email')
        history.append({'retry_field': 'email', 'executed': True, 'visual_changed': True})
        self.assertIsNone(retry_field(history))
        self.assertFalse(needs_recovery(history))

    def test_typing_or_discontinuous_screens_are_not_menu_cycles(self):
        history = [{'action': {'action': 'type'}, 'executed': True, 'visual_changed': True,
                    'before_sha256': a, 'after_sha256': b}
                   for a, b in [('A', 'B'), ('B', 'A'), ('A', 'B'), ('B', 'A')]]
        self.assertFalse(needs_recovery(history))
        for record in history:
            record['action']['action'] = 'click'
        history[2]['before_sha256'] = 'different'
        self.assertFalse(needs_recovery(history))


if __name__ == '__main__':
    unittest.main()
