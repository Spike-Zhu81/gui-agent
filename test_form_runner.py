"""Offline orchestration checks with simulated browser/model boundaries."""
import json
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import form_agent
from demo_agent import MODEL
from form_task import EXPECTED


class FormRunnerTest(unittest.TestCase):
    def test_six_step_form_flow_and_independent_verification(self):
        for wrong_category in (False, True):
            with self.subTest(wrong_category=wrong_category), tempfile.TemporaryDirectory() as tmp:
                steps = [
                    {'action': 'type', 'x': 200, 'y': 200, 'text': EXPECTED['name']},
                    {'action': 'type', 'x': 600, 'y': 200, 'text': EXPECTED['email']},
                    {'action': 'type', 'x': 300, 'y': 500, 'text': EXPECTED['notes']},
                    {'action': 'click', 'x': 500, 'y': 350, 'text': ''},
                    {'action': 'click', 'x': 500, 'y': 450, 'text': ''},
                    {'action': 'click', 'x': 300, 'y': 650, 'text': ''},
                ]
                calls = []

                class Browser:
                    current_url = ''
                    count = 0
                    closed = False
                    def set_page_load_timeout(self, value): pass
                    def set_window_size(self, *args): pass
                    def get(self, url): self.current_url = url
                    def quit(self): self.closed = True
                    def save_screenshot(self, filename):
                        Path(filename).write_bytes(f'fake-frame-{self.count}'.encode())
                    def execute_script(self, script):
                        if 'innerWidth' in script:
                            return [1076, 661]
                        values = {key: '' for key in EXPECTED}
                        for index, key in enumerate(('name', 'email', 'notes'), 1):
                            if self.count >= index:
                                values[key] = EXPECTED[key]
                        if self.count >= 5:
                            values['category'] = 'Feedback' if wrong_category else EXPECTED['category']
                        submission = {'submitted': self.count >= 6,
                                      'values': dict(values) if self.count >= 6 else {}}
                        return {'values': values, 'menu_open': self.count == 4, 'submission': submission}

                class Client:
                    def __init__(self, **kwargs): pass
                    def list(self): return types.SimpleNamespace(models=[types.SimpleNamespace(model=MODEL)])
                    def chat(self, **kwargs):
                        calls.append(kwargs)
                        return types.SimpleNamespace(message=types.SimpleNamespace(content=json.dumps(steps[len(calls)-1])))

                class Picture:
                    size = (1076, 661)
                    def __enter__(self): return self
                    def __exit__(self, *args): return False

                browser = Browser()
                fake_modules = {
                    'ollama': types.SimpleNamespace(Client=Client),
                    'PIL': types.SimpleNamespace(Image=types.SimpleNamespace(open=lambda path: Picture())),
                    'selenium': types.SimpleNamespace(webdriver=types.SimpleNamespace(
                        EdgeOptions=lambda: None, Edge=lambda **kwargs: browser)),
                }
                def execute(driver, action, *args):
                    driver.count += 1
                    return [100, 100]
                with patch.dict('sys.modules', fake_modules), patch.object(form_agent, 'ROOT', Path(tmp)), \
                     patch.object(form_agent, 'perform_action', execute):
                    result = form_agent.run_form(max_steps=6, pause=False)
                self.assertEqual(result['status'], 'failed' if wrong_category else 'success')
                self.assertEqual(result['steps'], 6)
                self.assertEqual(result['recovery_calls'], 0)
                self.assertTrue(browser.closed)
                self.assertEqual([call['format']['properties']['action']['enum'] for call in calls],
                                 [['type'], ['type'], ['type'], ['click'], ['click'], ['click']])
                folder = next((Path(tmp) / 'form_runs').iterdir())
                self.assertTrue((folder / 'report.md').exists())
                stored = json.loads((folder / 'result.json').read_text())
                self.assertEqual(stored['evaluation']['checks']['category'], not wrong_category)
                self.assertEqual(len((folder / 'actions.jsonl').read_text().splitlines()), 6)


if __name__ == '__main__':
    unittest.main()
