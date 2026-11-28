"""Optional ImGui storage controls. Core owns the implementation, not this UI."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
_storage = None
_draft = None
_message = ''
_cuda_path = ''
_future = None
_executor = None


def configure():
    global _message
    from cytools_core.shared_installation import InstallationStorage
    storage = InstallationStorage(ROOT)
    try: storage.apply_environment()
    except Exception as exc:
        # Keep Options available so a removed Toolkit or malformed setting can be repaired.
        _message = str(exc)
    return storage


def panel(native, tr, label):
    """Installation storage, CUDA Toolkit and shared models, as CyUI cards."""
    global _storage, _draft, _message, _cuda_path, _future, _executor
    import cyui
    import studio_layout as layout
    from cytools_core.shared_installation import InstallationStorage
    if _storage is None: _storage = InstallationStorage(ROOT)
    try:
        if _draft is None: _draft = _storage.configuration()
        with layout.card('##storage-cache', 'Download cache'):
            layout.hint(tr('Download cache: avoids repeated transfers. Python, PyTorch CUDA libraries and existing model installations remain local. No files are moved.'))
            cyui.space(4)
            with layout.form('##storage-form') as table:
                if table:
                    modes = ('local', 'shared')
                    layout.row('Download cache')
                    _draft['downloadMode'] = layout.choose('mode', _draft['downloadMode'], list(modes),
                                                           [tr('Local to this Tool'), tr('Shared folder')])
                    layout.row('Shared installation folder', 'The shared folder preference applies to this Windows/Linux user. Each Tool chooses whether to use it.')
                    _draft['sharedRoot'] = layout.text_input('shared-root', _draft['sharedRoot'])
                    layout.row('Current cache')
                    native.align_text_to_frame_padding(); cyui.text_dim(str(_storage.cache_root()))
            if cyui.button(label('Save storage settings'), 'outline'):
                _storage.configure(download_mode=_draft['downloadMode'], shared_root=_draft['sharedRoot'])
                _message = 'Saved. Restart the Tool after current jobs finish.'
        with layout.card('##storage-cuda', 'Shared CUDA Toolkit'):
            layout.hint(tr('Register an installed Toolkit to reuse its compiler. Select a version compatible with the engine. This does not replace the NVIDIA driver or PyTorch libraries.'))
            cyui.space(4)
            if _future is not None and _future.done():
                try:
                    record = _future.result()
                    _message = tr('Registered CUDA Toolkit')+' '+record['version']
                except Exception as exc: _message = str(exc)
                _future = None
            status = _storage.status()
            components = status['components']
            keys = ['']+[item['key'] for item in components]
            labels = [tr('Use engine defaults')]+[item['version']+' — '+item['path'] for item in components]
            selected = status['cudaComponent']
            if selected and selected not in keys:
                keys.append(selected); labels.append(tr('Selected CUDA Toolkit is unavailable'))
            with layout.form('##cuda-form') as table:
                if table:
                    layout.row('CUDA Toolkit for this Tool')
                    choice = layout.choose('cuda', selected if selected in keys else '', keys, labels)
                    if choice != (selected if selected in keys else ''):
                        _storage.select_cuda(choice); _message = 'Saved. Restart the Tool after current jobs finish.'
                    layout.row('CUDA Toolkit directory')
                    _cuda_path = layout.text_input('cuda-path', _cuda_path)
            with cyui.scoped_disabled(_future is not None or not _cuda_path.strip()):
                if cyui.button(label('Verify and register CUDA Toolkit'), 'outline'):
                    if _executor is None: _executor = ThreadPoolExecutor(max_workers=1)
                    _future = _executor.submit(_storage.register_cuda, _cuda_path)
            native.same_line()
            if cyui.button(label('Official CUDA downloads'), 'ghost'):
                import webbrowser
                webbrowser.open('https://developer.nvidia.com/cuda-downloads')
            if _future is not None:
                cyui.space(4); cyui.progress_bar(-1.0)
            cyui.space(4)
            layout.hint(tr('Gated models still require your own account and license acceptance. Use the model installation tab; credentials never enter this shared folder.'))
    except Exception as exc:
        _message = str(exc)
    if _message:
        cyui.callout('info', tr(_message)); cyui.space(8)
    model_hub_panel(native, tr, label)


def cli():
    import argparse
    from cytools_core.shared_installation import InstallationStorage
    parser = argparse.ArgumentParser(description='CyTools local/shared installation storage')
    sub = parser.add_subparsers(dest='action',required=True)
    sub.add_parser('status')
    config = sub.add_parser('configure'); config.add_argument('--mode',choices=['local','shared'],required=True); config.add_argument('--shared-root')
    register = sub.add_parser('register-cuda'); register.add_argument('path')
    select = sub.add_parser('select-cuda'); select.add_argument('key',help='Registered key, or default')
    args = parser.parse_args(); storage = InstallationStorage(ROOT)
    try:
        if args.action == 'status': result = storage.status()
        elif args.action == 'configure': result = storage.configure(download_mode=args.mode,shared_root=args.shared_root)
        elif args.action == 'register-cuda': result = storage.register_cuda(args.path)
        else: result = storage.select_cuda('' if args.key=='default' else args.key)
        print(json.dumps(result,ensure_ascii=True)); return 0
    except Exception as exc:
        print(json.dumps({'state':'Failed','code':getattr(exc,'code',type(exc).__name__),'message':str(exc)},ensure_ascii=True)); return 1


if __name__ == '__main__': raise SystemExit(cli())


def model_hub_panel(native, tr, label):
    from engine_peer import draw_panel
    draw_panel(native, tr, label)
    import cyui
    import studio_layout as layout
    from shared_models import assets
    if assets.hub is None:
        return
    sync = assets.hub.local_models
    report = sync.snapshot()
    message = {'Unavailable': 'Waiting for CyModelHub', 'Running': 'Synchronizing local models',
               'Completed': 'Synchronization complete', 'CompletedWithErrors': 'Synchronization complete',
               'Failed': 'Synchronization failed'}.get(report['state'])
    tone = {'Running': 'info', 'Completed': 'success', 'CompletedWithErrors': 'warning', 'Failed': 'error'}.get(report['state'], 'neutral')
    with layout.card('##model-hub', 'Shared models'):
        if message:
            cyui.badge(tr(message), tone)
        if report['state'] == 'Running':
            cyui.space(4); cyui.progress_bar(-1.0)
        with layout.form('##hub-form') as table:
            if table:
                for key, title in (('registered', 'Models registered'), ('alreadyRegistered', 'Models already registered'),
                                   ('failed', 'Models with errors')):
                    if key in report:
                        layout.row(title); native.align_text_to_frame_padding(); native.text(str(report[key]))
        if report.get('error'):
            cyui.callout('error', report['error']['message'])
        for model in report.get('models', []):
            if model.get('error'):
                layout.tone_text('warning', model['path'] + ' · ' + model['error']['message'])
        cyui.space(4)
        with cyui.scoped_disabled(report['state'] == 'Running'):
            if cyui.button(label('Refresh shared model catalogue'), 'outline'):
                sync.start()
