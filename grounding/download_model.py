from huggingface_hub import snapshot_download
from common import MODEL, REVISION

print(snapshot_download(MODEL, revision=REVISION, allow_patterns=[
    '*.json', '*.jinja', '*.txt', '*.safetensors', 'LICENSE', 'README.md'], max_workers=4), flush=True)
