"""Workflow-guided vision actions with independent DOM checks, not DOM positioning."""
import copy
import json

from demo_agent import SCHEMA
from recovery import BOX_SCHEMA

# Local task verifier: these values choose/check a subtask, never supply coordinates.
INSPECT_FORM = """
return {
  values: {
    name: document.querySelector('#name').value,
    email: document.querySelector('#email').value,
    notes: document.querySelector('#notes').value,
    category: document.querySelector('#category-value').textContent
  },
  menu_open: document.querySelector('#category').getAttribute('aria-expanded') === 'true',
  submission: window.formResult
};
"""


def choose_goal(state, expected):
    values = state.get('values', {})
    for field in ('name', 'email', 'notes'):
        if values.get(field) != expected[field]:
            if state.get('menu_open'):
                return {'stage': 'close_category', 'field': 'category', 'action': 'click', 'text': ''}
            return {'stage': 'fill_' + field, 'field': field, 'action': 'type', 'text': expected[field]}
    if values.get('category') != expected['category']:
        return {'stage': 'choose_category' if state.get('menu_open') else 'open_category',
                'field': 'category', 'action': 'click', 'text': ''}
    submission = state.get('submission') or {}
    submitted_values = submission.get('values') or {}
    complete = (submission.get('submitted') is True
                and all(submitted_values.get(k) == v for k, v in expected.items()))
    return {'stage': 'complete' if complete else 'submit', 'field': '',
            'action': 'done' if complete else 'click', 'text': ''}


def goal_satisfied(goal, state, expected):
    if goal['action'] == 'type':
        return state.get('values', {}).get(goal['field']) == expected[goal['field']]
    if goal['stage'] == 'open_category':
        return state.get('menu_open') is True
    if goal['stage'] == 'close_category':
        return state.get('menu_open') is False
    if goal['stage'] == 'choose_category':
        return state.get('values', {}).get('category') == expected['category']
    return choose_goal(state, expected)['stage'] == 'complete'


def validate_type_target(goal, focused_name):
    if goal['action'] != 'type' or focused_name != goal['field']:
        raise ValueError(f"Wrong field focused. Re-localize the {goal['field']} field; no text was sent.")


def validate_goal_action(action, goal):
    if action['action'] != goal['action'] or action['text'] != goal['text']:
        raise ValueError('Action must match the current subtask and its required text.')


def goal_schema(goal, recovery):
    schema = copy.deepcopy(BOX_SCHEMA if recovery else SCHEMA)
    schema['properties']['action']['enum'] = [goal['action']]
    schema['properties']['text']['enum'] = [goal['text']]
    return schema


def goal_prompt(image_size, goal, history, recovery, expected):
    if goal['action'] == 'type':
        target = (
            f"Fill ONLY the field labeled {goal['field'].title()} with EXACTLY {goal['text']!r}. "
            'Locate the editable rectangle next to/below that label, not the label itself or the gap between fields. '
            'Other filled fields must remain intact. '
        )
    elif goal['stage'] == 'open_category':
        target = 'Click the Category dropdown control once to open its options. '
    elif goal['stage'] == 'close_category':
        target = 'Click the Category dropdown control once to close the expanded list before filling text fields. '
    elif goal['stage'] == 'choose_category':
        target = (
            f"Click the {expected['category']!r} OPTION ROW in the currently expanded list. "
            'Do not click the Category dropdown header. The option row is below the header. '
        )
    elif goal['stage'] == 'submit':
        target = 'Click the Submit request button. All four field values have been checked by the task controller. '
    else:
        target = 'The submitted values are verified. Return done. '
    last_feedback = history[-1].get('feedback', '') if history else ''
    location = (
        'Re-localize the full target rectangle from this screenshot. Return box=[left,top,right,bottom]. '
        'The executor will click the center. Do not reuse a previous failed location. '
        if recovery else 'Return x,y for the center of the target. '
    )
    return (
        'You are the visual locator for a local form workflow. Perform ONLY the current subtask. '
        f"CURRENT SUBTASK: {goal['stage']}. " + target + location +
        f'The screenshot is {image_size[0]} by {image_size[1]} pixels. '
        'Return coordinates NORMALIZED to 0..1000, NOT pixels. '
        'Top-left is (0,0), bottom-right is (1000,1000). '
        f"Use action={goal['action']!r} and text={goal['text']!r}. "
        'The controller chooses the next subtask only after checking this one. '
        f'Previous execution feedback: {last_feedback}. '
        f'Return JSON matching {json.dumps(goal_schema(goal, recovery))}.'
    )
