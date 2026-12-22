import types
import unittest
from unittest.mock import patch

from form_agent import perform_action


class FieldGuardTest(unittest.TestCase):
    def test_recorded_misclick_never_sends_ctrl_a_or_overwrites_name(self):
        pointer_calls, keyboard_calls = [], []

        class Pointer:
            def __init__(self, driver): self.pointer_action = self
            def move_to_location(self, x, y): pointer_calls.append(('move', x, y))
            def click(self): pointer_calls.append(('click',))
            def perform(self): pass

        class Keyboard:
            def __init__(self, driver): keyboard_calls.append('created')

        values = {'value': 'Alex Chen', 'readOnly': False, 'disabled': False}
        focused = types.SimpleNamespace(tag_name='input',
            get_attribute=lambda key: {'type': 'text', 'name': 'name'}.get(key),
            get_property=lambda key: values.get(key))
        driver = types.SimpleNamespace(switch_to=types.SimpleNamespace(active_element=focused))
        modules = {
            'selenium': types.ModuleType('selenium'),
            'selenium.webdriver': types.ModuleType('selenium.webdriver'),
            'selenium.webdriver.common': types.ModuleType('selenium.webdriver.common'),
            'selenium.webdriver.common.actions': types.ModuleType('selenium.webdriver.common.actions'),
            'selenium.webdriver.common.actions.action_builder': types.SimpleNamespace(ActionBuilder=Pointer),
            'selenium.webdriver.common.action_chains': types.SimpleNamespace(ActionChains=Keyboard),
            'selenium.webdriver.common.keys': types.SimpleNamespace(Keys=types.SimpleNamespace(CONTROL='CTRL')),
        }
        action = {'action': 'type', 'x': 308, 'y': 246, 'text': 'Please send the project guide.'}
        goal = {'action': 'type', 'field': 'notes', 'text': action['text'], 'stage': 'fill_notes'}
        with patch.dict('sys.modules', modules), self.assertRaisesRegex(ValueError, 'Wrong field'):
            perform_action(driver, action, (1076, 661), (1076, 661), goal)
        self.assertEqual(pointer_calls[0], ('move', 331, 162))
        self.assertEqual(keyboard_calls, [])
        self.assertEqual(values['value'], 'Alex Chen')


if __name__ == '__main__':
    unittest.main()
