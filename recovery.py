"""Re-localize from the screenshot after a click fails to complete the task."""
import json

BOX_SCHEMA = {
    'type': 'object',
    'properties': {
        'action': {'type': 'string', 'enum': ['click', 'type', 'done']},
        'box': {'type': 'array', 'minItems': 4, 'maxItems': 4,
                'items': {'type': 'integer', 'minimum': 0, 'maximum': 1000}},
        'text': {'type': 'string'},
    },
    'required': ['action', 'box', 'text'],
    'additionalProperties': False,
}


def should_relocalize(history):
    if not history or history[-1].get('verified_success'):
        return False
    last = history[-1]
    return (last.get('planning_mode') == 'relocalize'
            or last.get('action', {}).get('action') == 'click')


def box_to_action(data):
    if not isinstance(data, dict) or set(data) != {'action', 'box', 'text'}:
        raise ValueError('Expected action, box and text fields only.')
    if data['action'] not in ('click', 'type', 'done'):
        raise ValueError('Unsupported recovery action.')
    box = data['box']
    if (not isinstance(box, list) or len(box) != 4
            or any(type(v) is not int or not 0 <= v <= 1000 for v in box)):
        raise ValueError('Box must contain four integer coordinates in 0..1000.')
    left, top, right, bottom = box
    if data['action'] == 'done':
        return {'action': 'done', 'x': 0, 'y': 0, 'text': data['text']}
    if left >= right or top >= bottom:
        raise ValueError('Bounding box must have positive width and height.')
    return {'action': data['action'], 'x': (left + right) // 2,
            'y': (top + bottom) // 2, 'text': data['text']}


def repeated_failed_click(action, history):
    if action['action'] != 'click':
        return False
    for record in reversed(history):
        prior = record.get('action', {})
        # A button may have been correctly targeted before the query was corrected.
        if prior.get('action') == 'type' and record.get('executed'):
            return False
        if (prior.get('action') == 'click' and not record.get('verified_success', False)
                and prior.get('x') == action['x'] and prior.get('y') == action['y']):
            return True
    return False


def recovery_prompt(image_size, history):
    # Deliberately do not repeat earlier coordinates, which could anchor a new estimate.
    retry_note = ''
    if history and history[-1].get('error'):
        retry_note = f" Last response was rejected: {history[-1]['error']}."
    return (
        'The task is not complete after the earlier click. Reinspect the CURRENT screenshot '
        'and independently locate the visible target rectangle. '
        'Task: enter exactly GUI Agent into the search input and click Search. '
        'First read the current input: if it already contains exactly GUI Agent, choose click '
        'and give the bounding box of the Search BUTTON itself. If the text is missing or '
        'incorrect, choose type, give the input box, and set text to GUI Agent. '
        'Use done only if the page visibly says Search submitted: GUI Agent. '
        'Identify the actual button edges; the button need not align with the input center. '
        f'The screenshot is {image_size[0]} by {image_size[1]} pixels. '
        'Return box=[left,top,right,bottom], with each coordinate NORMALIZED to 0..1000. '
        'The entire image spans [0,0,1000,1000]. Do not return pixel coordinates. '
        'For click/done use empty text; for done use box=[0,0,0,0]. '
        'The executor will click the CENTER of your rectangle. '
        f'Return JSON matching {json.dumps(BOX_SCHEMA)}.{retry_note}'
    )
