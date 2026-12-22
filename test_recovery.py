import unittest

from recovery import box_to_action, should_relocalize, repeated_failed_click
from demo_agent import to_viewport


class RecoveryTest(unittest.TestCase):
    def test_normal_typing_does_not_trigger_recovery(self):
        self.assertFalse(should_relocalize([]))
        self.assertFalse(should_relocalize([
            {'action': {'action': 'type'}, 'verified_success': False}]))

    def test_failed_click_triggers_relocalization(self):
        self.assertTrue(should_relocalize([
            {'action': {'action': 'click'}, 'verified_success': False}]))

    def test_invalid_recovery_output_keeps_recovery_active(self):
        self.assertTrue(should_relocalize([
            {'planning_mode': 'relocalize', 'error': 'Invalid JSON'}]))

    def test_verified_success_does_not_trigger_recovery(self):
        self.assertFalse(should_relocalize([
            {'planning_mode': 'relocalize', 'verified_success': True}]))

    def test_box_center_maps_into_seed44_button(self):
        # Independently measured from the user's screenshot; never sent to the agent.
        action = box_to_action({'action': 'click', 'box': [328, 626, 458, 712], 'text': ''})
        self.assertEqual((action['x'], action['y']), (393, 669))
        x, y = to_viewport(action['x'], action['y'], (1076, 661), (1076, 661))
        self.assertTrue(353 <= x < 493 and 414 <= y < 470)

    def test_invalid_boxes_are_rejected(self):
        for box in [[500, 400, 300, 600], [-1, 20, 30, 40], [0, 0, 1001, 40],
                    [10, 10, 10, 20], [True, 10, 20, 30], [1, 2, 3]]:
            with self.subTest(box=box), self.assertRaises(ValueError):
                box_to_action({'action': 'click', 'box': box, 'text': ''})

    def test_identical_failed_click_is_blocked_but_new_position_allowed(self):
        history = [{'action': {'action': 'click', 'x': 500, 'y': 671, 'text': ''},
                    'verified_success': False}]
        self.assertTrue(repeated_failed_click(
            {'action': 'click', 'x': 500, 'y': 671, 'text': ''}, history))
        self.assertFalse(repeated_failed_click(
            {'action': 'click', 'x': 393, 'y': 669, 'text': ''}, history))
        self.assertFalse(repeated_failed_click(
            {'action': 'type', 'x': 500, 'y': 671, 'text': 'GUI Agent'}, history))

    def test_typing_remains_available_if_screenshot_shows_wrong_input(self):
        action = box_to_action({'action': 'type', 'box': [200, 300, 700, 400],
                                'text': 'GUI Agent'})
        self.assertEqual(action, {'action': 'type', 'x': 450, 'y': 350, 'text': 'GUI Agent'})

    def test_editing_input_allows_retry_of_previously_failed_button(self):
        click = {'action': 'click', 'x': 400, 'y': 600, 'text': ''}
        history = [{'action': click, 'verified_success': False},
                   {'action': {'action': 'type'}, 'executed': True, 'verified_success': False}]
        self.assertFalse(repeated_failed_click(click, history))
        history[-1]['executed'] = False
        self.assertTrue(repeated_failed_click(click, history))


if __name__ == '__main__':
    unittest.main()
