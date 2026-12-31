"""Run an isolated synthetic library for manual browser checks."""

import argparse
import tempfile
import signal

from fixture import make_app


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=18083)
    parser.add_argument('--theme', type=int, choices=[0, 1], default=0)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='calibre-web-preview-') as directory:
        app = make_app(directory)
        from cps import config
        config.config_theme = args.theme
        app.config['TESTING'] = False
        def stop(signum, frame):
            raise KeyboardInterrupt
        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        try:
            app.run(host='127.0.0.1', port=args.port, debug=False, use_reloader=False)
        except KeyboardInterrupt:
            pass
        finally:
            from cps import ub
            ub.dispose()
