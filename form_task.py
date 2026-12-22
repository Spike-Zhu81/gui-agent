"""Task-specific planning and independent evaluation for a local request form."""
import copy
import json

from demo_agent import SCHEMA
from recovery import BOX_SCHEMA

FORM_VERSION = '1.6-workflow-guided-form'
EXPECTED = {
    'name': 'Alex Chen',
    'email': 'alex@example.com',
    'category': 'Feature request',
    'notes': 'Please send the project guide.',
}


def evaluate_submission(state):
    state = state if isinstance(state, dict) else {}
    values = state.get('values')
    values = values if isinstance(values, dict) else {}
    submitted = state.get('submitted') is True
    checks = {key: values.get(key) == expected for key, expected in EXPECTED.items()}
    return {'success': submitted and all(checks.values()), 'submitted': submitted,
            'checks': checks, 'actual': values}


def visual_cycle_states(history):
    """Find two complete A-B-A-B-A cycles made only of executed clicks."""
    for end in range(len(history), 3, -1):
        block = history[end - 4:end]
        if not all(r.get('executed') and r.get('action', {}).get('action') == 'click' for r in block):
            continue
        before = [r.get('before_sha256') for r in block]
        after = [r.get('after_sha256') for r in block]
        if (all(before) and all(after) and before[0] != after[0]
                and before[1:] == after[:-1]
                and after == [before[1], before[0], before[1], before[0]]):
            return {before[0], before[1]}
    return set()


def retry_field(history):
    if not history or not history[-1].get('error'):
        return None
    last = history[-1]
    if last.get('retry_field') in EXPECTED:
        return last['retry_field']
    action = last.get('action', {})
    if action.get('action') == 'type' and not last.get('executed'):
        return next((key for key, value in EXPECTED.items()
                     if key != 'category' and value == action.get('text')), None)
    return None


def recovery_reason(history):
    if not history:
        return None
    last = history[-1]
    if retry_field(history):
        return 'retry_field'
    if last.get('error'):
        return 'action_error'
    if last.get('after_sha256') in visual_cycle_states(history):
        return 'visual_cycle'
    if last.get('visual_changed') is False:
        return 'no_change'
    return None


def needs_recovery(history):
    return recovery_reason(history) is not None


def action_schema(history, recovery):
    schema = copy.deepcopy(BOX_SCHEMA if recovery else SCHEMA)
    field = retry_field(history) if recovery else None
    if field:
        schema['properties']['action']['enum'] = ['type']
        schema['properties']['text']['enum'] = [EXPECTED[field]]
    return schema


def repeat_without_change(action, history):
    return bool(history and history[-1].get('visual_changed') is False
                and history[-1].get('action') == action)


def accepts_text(tag, input_type, readonly, disabled):
    if readonly or disabled:
        return False
    return tag == 'textarea' or (tag == 'input' and input_type in ('text', 'email', 'search', 'tel', 'url', ''))


def build_prompt(image_size, history, recovery):
    # Explicit allowlist: DOM-based verification stays outside the model's context.
    recent = [{key: record[key] for key in ('action', 'feedback', 'visual_changed', 'executed')
               if key in record} for record in history[-4:]]
    base = (
        'You operate the LOCAL request form shown in the screenshot. Complete and submit it '
        f'with these EXACT values: {json.dumps(EXPECTED)}. '
        'Choose only ONE next action from the current screenshot. '
        'Read the fields before acting. Preserve any value that is already correct; '
        'fill an unfinished or incorrect field. type clicks that field and REPLACES its text. '
        'Category is a dropdown: click it to open, then in a later action click the visible '
        'Feature request option. Opening the dropdown is valid intermediate progress. '
        'Use click for the dropdown and options, never type. '
        'Click Submit request only after all four values look correct. '
        'Use done only after submitting the correct values; claiming done does not count as success. '
        'If the page shows a validation error, correct the field and submit again. '
        f'The screenshot size is {image_size[0]} by {image_size[1]} pixels. '
        'All coordinates must be NORMALIZED to 0..1000, NOT pixels. '
        'The image top-left is (0,0), bottom-right (1000,1000), center (500,500). '
    )
    if recovery:
        # Exclude the previous numerical positions to avoid anchoring re-localization.
        error = history[-1].get('feedback', '') if history else ''
        field = retry_field(history)
        if field:
            focus = (
                f'RETRY FIELD: {field}. The next action must be type into the input labeled {field}. '
                f'Use exactly this text: {EXPECTED[field]}. '
                'Locate the full editable rectangle belonging to that label, not the label or gap between fields. '
                'Correct this failed input before switching to another field or the category dropdown. '
            )
        elif recovery_reason(history) == 'visual_cycle':
            focus = (
                'A repeated two-state visual cycle was detected: opening and closing a menu is not task progress. '
                'Inspect whether the Category options are CURRENTLY visible. If Feature request is visible '
                'in the option list, return the bounding box of that OPTION ROW, not the Category header. '
                'If the list is closed and the required category is not selected, open it once. '
                'If Feature request is already selected, leave it and complete another unfinished field. '
            )
        else:
            focus = ''
        return base + focus + (
            'The previous action produced no visible progress or was rejected. '
            'Independently re-localize the appropriate target rectangle using this screenshot. '
            'Return box=[left,top,right,bottom] in 0..1000 coordinates. The executor clicks its center. '
            'For click/done use empty text. For done use box=[0,0,0,0]. '
            f'Last feedback: {error}. Return JSON matching {json.dumps(action_schema(history, True))}.'
        )
    return base + (
        'Return the target center as x,y. For click/done use empty text; for done use x=0,y=0. '
        f'Recent actions: {json.dumps(recent)}. Return JSON matching {json.dumps(SCHEMA)}.'
    )
