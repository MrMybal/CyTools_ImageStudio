import sys
from cytools_core.transports.cli import run_cli
from settings import DATA
from studio_runtime import create_runtime


if __name__ == '__main__':
    import sys
    if '--engine-host' in sys.argv[1:]:
        from engine_peer import serve
        raise SystemExit(serve(create_runtime, sys.argv[1:]))
    argv = sys.argv[1:]
    if not any(item == '--data-dir' or item.startswith('--data-dir=') for item in argv):
        argv = ['--data-dir', str(DATA / 'jobs'), *argv]
    from mcp_documentation import mcp_options
    raise SystemExit(run_cli(create_runtime, argv, **mcp_options(argv)))
