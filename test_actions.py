import unittest

from demo_agent import validate_action, to_viewport, is_success


class ActionsTest(unittest.TestCase):
    def test_high_dpi_coordinates(self):
        self.assertEqual(to_viewport(500, 500, (1800, 1200), (900, 600)), (450, 300))

    def test_recorded_coordinates_land_inside_actual_controls(self):
        # Bounds read from the user's 1076 x 661 screenshot, not used by the agent.
        for point, bounds in [((310, 482), (218, 287, 858, 346)),
                              ((256, 587), (218, 366, 357, 421))]:
            x, y = to_viewport(*point, (1076, 661), (1076, 661))
            left, top, right, bottom = bounds
            self.assertTrue(left <= x < right and top <= y < bottom, (x, y, bounds))

    def test_normalized_bottom_right_stays_inside_viewport(self):
        self.assertEqual(to_viewport(1000, 1000, (1800, 1200), (900, 600)), (899, 599))

    def test_accept_normalized_coordinates_above_image_height(self):
        action = {'action': 'click', 'x': 900, 'y': 900, 'text': ''}
        self.assertEqual(validate_action(action), action)

    def test_reject_coordinates_outside_normalized_range(self):
        for x, y in [(-1, 20), (1001, 20), (20, 1001)]:
            with self.assertRaises(ValueError):
                validate_action({'action': 'click', 'x': x, 'y': y, 'text': ''})

    def test_reject_unsupported_actions_and_keys(self):
        for action in [
            {'action': 'shell', 'x': 1, 'y': 1, 'text': ''},
            {'action': 'type', 'x': 1, 'y': 1, 'text': '\ue007'},
            {'action': 'click', 'x': True, 'y': 1, 'text': ''},
        ]:
            with self.assertRaises(ValueError):
                validate_action(action)

    def test_accept_valid_typing(self):
        action = {'action': 'type', 'x': 200, 'y': 100, 'text': 'GUI Agent'}
        self.assertEqual(validate_action(action), action)

    def test_only_actual_submission_is_success(self):
        for state in [None, {}, {'submitted': False, 'query': 'GUI Agent'},
                      {'submitted': True, 'query': 'wrong'}, {'action': 'done'}]:
            self.assertFalse(is_success(state))
        self.assertTrue(is_success({'submitted': True, 'query': 'GUI Agent'}))


if __name__ == '__main__':
    unittest.main()
