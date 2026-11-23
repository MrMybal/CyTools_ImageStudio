"""CyModelHub integration for this Tool’s model catalogue."""
from cytools_core.model_assets import ModelAssets, discovered, package

assets = ModelAssets()


import json
from pathlib import Path


def catalog():
    value = json.loads(Path(__file__).with_name('model_catalog.json').read_text('utf-8'))
    return value.values() if isinstance(value, dict) else value


def detect_local_models():
    from settings import read, CATEGORIES
    config = read()
    roots = [{'path': config['models'], 'category': 'library'}, *config['roots']]
    if config.get('main'):
        roots.append({'path': str(Path(config['main']).parent/'models'), 'category': 'library'})
    paths = set()
    for item in roots:
        root = Path(item['path']).expanduser().resolve()
        candidates = [root] if item['category'] != 'library' else [root/alias for values in CATEGORIES.values() for alias in values]
        for directory in candidates:
            if directory.is_dir():
                paths.update(str(path.resolve()) for path in directory.rglob('*')
                             if path.is_file() and path.suffix.lower() in ('.gguf', '.safetensors', '.sft', '.pt', '.pth', '.ckpt', '.onnx'))
    return [{'path': path, 'verify': 'hashes'} for path in sorted(paths)]


# Last verified shared location per (sha256, filename). A transient CyModelHub outage must not
# drop a path that still exists: that would change the engine signature and restart ComfyUI.
_resolved = {}


def shared_catalog_paths(config):
    result = {}
    base = Path(config['models']).expanduser()
    entries = [item.get('download', {}) for item in catalog()]
    entries.extend(config.get('sharedModelReferences', []))
    for download in entries:
        category, name = download.get('category'), download.get('filename')
        if not category or not name or (base/category/name).is_file():
            continue
        key = (download.get('sha256'), name)
        path = assets.shared_file(download.get('sha256'), filename=name)
        if path is None and key in _resolved and _resolved[key].is_file():
            path = _resolved[key]
        if path is not None:
            _resolved[key] = Path(path)
            result.setdefault(category, []).append(str(path.parent))
    return result
