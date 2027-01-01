"""CPU-only contract checks. No model, network, or browser required."""

from io import StringIO
import json
from unittest import TestCase, main
from unittest.mock import Mock

if __package__:
    from . import planner
else:
    import planner


def page():
    return dict(goal="Finish", text="Review", history=[], controls=[
        dict(kind="button", label="Back", value=""), dict(kind="button", label="Done")])


class PlannerTests(TestCase):
    def setUp(self):
        self.tok = Mock()
        self.tok.apply_chat_template.return_value = [10, 20]

    def test_prompt_preserves_candidate_order(self):
        data = page()
        data["history"] = ["Start", "Next"]
        ids, letters = planner.encode(self.tok, data)
        self.assertEqual((ids, letters), ([10, 20], "AB"))
        call = self.tok.apply_chat_template.call_args
        self.assertEqual(call.args[0][1]["content"],
                         "Goal: Finish\nReview\nRecent: Start; Next\nActions:\nA. button Back\nB. button Done")
        self.assertFalse(call.kwargs["enable_thinking"])

    def test_limits_and_unexpected_labels(self):
        data = page()
        data["controls"] *= 13
        self.assertEqual(planner.encode(self.tok, data)[1][-1], "Z")
        for bad in (dict(data, controls=[]), dict(data, controls=data["controls"] * 2),
                    dict(data, controls=[{"kind": "button"}]), dict(data, answer=1),
                    dict(data, history="Start")):
            with self.assertRaises(planner.RequestError):
                planner.encode(self.tok, bad)
        self.tok.apply_chat_template.return_value = [1] * 2048
        with self.assertRaises(planner.RequestError):
            planner.encode(self.tok, data)

    def test_protocol_does_not_fall_back_or_echo_request(self):
        model = Mock(adapter=None)
        model.score.return_value = dict(index=0, p=[0.75, 0.25])
        req = dict(role="nav", data=page(), lora=False)
        requests = ["bad json", json.dumps(dict(req, lora=1)), json.dumps(dict(req, lora=True)),
                    json.dumps(req), '{"quit":true}', json.dumps(req)]
        output = StringIO()
        planner.serve(model, requests, output)
        ready, *errors, ok = map(json.loads, output.getvalue().splitlines())
        self.assertEqual(ready, {"ready": True, "adapter": False})
        self.assertEqual(len(errors), 3)
        self.assertTrue(all("error" in record for record in errors))
        self.assertEqual(ok, model.score.return_value)
        self.assertNotIn("Review", output.getvalue())
        model.score.assert_called_once_with(page(), False)

    def test_adapter_switch_requests(self):
        model = Mock()
        model.score.side_effect = lambda data, enabled: {"enabled": enabled}
        requests = [json.dumps(dict(role="nav", data=page(), lora=flag)) for flag in [False, True, False]]
        output = StringIO()
        planner.serve(model, requests, output)
        ready, *results = map(json.loads, output.getvalue().splitlines())
        self.assertTrue(ready["adapter"])
        self.assertEqual([r["enabled"] for r in results], [False, True, False])


if __name__ == "__main__":
    main()
