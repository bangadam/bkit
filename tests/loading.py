#!/usr/bin/env python3
"""Loading and unlimited role-wait cancellation regression receipts."""
import argparse
import json
import pathlib
import tempfile
import time
import threading
from concurrent.futures import ThreadPoolExecutor

REAL_TEXT = ''.join(f'<p>Paragraph {i}: ordinary readable text describing the report and its contents.</p>' for i in range(12))

from parity import Driver, PAGES, U, H
from parallel import good, launch, finish, require

PAGES['loading-role'] = REAL_TEXT + """<script>window.clicks=0;setTimeout(()=>{document.body.insertAdjacentHTML('beforeend', '<label><input type=checkbox onchange="window.clicks++">Late</label>')},1800)</script><p>Waiting</p>"""


PAGES['loading-role-truncated'] = '<iframe src="@OTHER@/plain" style="transform:rotate(5deg)"></iframe>' + PAGES['loading-role']

original_get = H.do_GET
release = threading.Event()
armed = threading.Event()
requested = threading.Event()
delivered = threading.Event()
RESOURCE = {
    'script': (b'window.resourceReady=true', 'application/javascript', 'window.resourceReady===true'),
    'image': (b'<svg xmlns="http://www.w3.org/2000/svg" width="2" height="2"/>', 'image/svg+xml', 'document.getElementById("asset").naturalWidth===2'),
    'stylesheet': (b'body{--resource-ready:yes}', 'text/css', 'getComputedStyle(document.body).getPropertyValue("--resource-ready").trim()==="yes"'),
    'iframe': (b'<p id="ready">ready</p>', 'text/html', '!!document.getElementById("asset").contentDocument.getElementById("ready")'),
}


def loading_get(handler):
    if handler.path.split('?')[0] in ('/deadline-page', '/deadline-history', '/unpainted-css', '/unpainted-script'):
        return handler.send(('<!doctype html>' + PAGES[handler.path.strip('/').split('?')[0]]).encode(), [('Content-Type', 'text/html'), ('Cache-Control', 'no-store')])
    if handler.path.startswith('/deadline-hang'):
        time.sleep(30)
        return
    if handler.path == '/hang-before':
        release.wait(30)
        return
    if handler.path == '/history-gate':
        if not release.wait(30):
            return
        return handler.send(b'window.historyGateReady=true', [('Content-Type', 'application/javascript')])
    if handler.path.startswith('/hang-resource-'):
        kind = handler.path.split('-')[-1]
        requested.set()
        if armed.is_set() and not release.wait(30):
            return
        body, mime, _ = RESOURCE[kind]
        try:
            handler.send(body, [('Content-Type', mime), ('Cache-Control', 'no-store')])
            delivered.set()
        except (BrokenPipeError, ConnectionResetError):
            pass
        return
    if handler.path == '/slow-resource':
        time.sleep(.4)
        return handler.send(b'window.resourceReady=true', [('Content-Type', 'application/javascript')])
    if handler.path == '/hang-after':
        handler.send_response(200)
        handler.send_header('Content-Type', 'text/html')
        handler.send_header('Content-Length', '10000')
        handler.end_headers()
        handler.wfile.flush()
        release.wait(20)
        return
    return original_get(handler)


H.do_GET = loading_get
PAGES['loading-healthy'] = REAL_TEXT + '<p>Healthy</p><script src="/slow-resource"></script>'
PAGES['deadline-page'] = '<h1>Report</h1>' + REAL_TEXT + '<button id=b>Go</button><input id=name><script src="/deadline-hang.js"></script>'
PAGES['deadline-history'] = '<h1>Report</h1>' + REAL_TEXT + '<button id=b>Go</button><img src="/deadline-hang.png">'
PAGES['unpainted-css'] = '<head><link rel=stylesheet href="/deadline-hang.css"></head><body>' + REAL_TEXT + '<button id=b>Go</button><input id=name>'
PAGES['unpainted-script'] = '<head><script src="/deadline-hang.js"></script></head><body>' + REAL_TEXT + '<button id=b>Go</button><input id=name>'
for kind, tag in {
    'image': '<img id=asset src="/hang-resource-image">',
    'script': '<script src="/hang-resource-script"></script>',
    'stylesheet': '<link rel=stylesheet href="/hang-resource-stylesheet">',
    'iframe': '<iframe id=asset src="/hang-resource-iframe"></iframe>',
}.items():
    PAGES['loading-' + kind] = REAL_TEXT + '<p id=main>New document</p><label>Name<input id=name></label><button onclick="this.textContent=\'Clicked\'">Click me</button>' + tag
    PAGES['history-' + kind] = PAGES['loading-' + kind] + ('<script src="/history-gate"></script>' if kind != 'script' else '')


def resource(k, kind, operation='open', supported=True, later=False, timeout='2500', text=False):
    release.clear()
    armed.clear()
    url = U + '/loading-' + kind
    if operation in ('goto', 'tab-new', 'reload'):
        good(k, 'open', url if operation == 'reload' else U + '/plain')
    elif operation in ('back', 'forward'):
        # WebKit may restore an interrupted document without refetching its
        # missing resource; the engine's actual status defines loading.
        if not supported:
            raise RuntimeError('history loading setup requires allowLoading; strict legacy history is not exercised')
        armed.set()
        url = U + '/history-' + kind
        if operation == 'forward':
            good(k, 'open', U + '/plain')
            good(k, '--timeout', '2500', '--no-report', 'goto', url)
            good(k, 'back')
        else:
            good(k, '--timeout', '2500', '--no-report', 'open', url)
            good(k, 'goto', U + '/plain')
    requested.clear()
    delivered.clear()
    armed.set()
    args = (['--timeout', timeout] if timeout else []) + ([] if text else ['--json']) + [operation]
    if operation in ('open', 'goto', 'tab-new'):
        args.append(url)
    row = k.go(args)
    if not supported:
        require(row['rc'] in (4, 5), 'legacy engine must fail: ' + str(row))
        require('allowLoading' in row['stdout'] or 'result is unknown' in row['stdout'], 'missing actionable legacy failure')
        return
    require(row['rc'] == 0, 'committed document must succeed: ' + str(row))
    loading = json.loads(good(k, '--json', 'status')['stdout'])['loading']
    require(type(loading) is bool, 'status loading must be boolean')
    if operation not in ('back', 'forward'):
        require(loading is True, 'new navigation lost loading')
    if text:
        require(('still loading' in row['stdout']) == loading, 'navigation line disagrees with status')
    else:
        require(json.loads(row['stdout'])['loading'] == loading, 'navigation loading disagrees with status')
    if loading:
        require(requested.wait(1), 'resource was not requested')
    require(k.value('document.getElementById("main").textContent') == 'New document', 'new document is not readable')
    status = good(k, 'status')
    require(('still loading' in status['stdout']) == loading, 'status line disagrees with loading')
    failures = []
    if later:
        drawn = k.value('new Promise(resolve=>{let done=false;requestAnimationFrame(()=>{done=true;resolve(true)});setTimeout(()=>{if(!done)resolve(false)},250)})')
        require(drawn in (True, False), 'paint observation failed')
        good(k, 'snapshot')
        for command in (['click', 'button'], ['fill', '#name', 'Ada']):
            result = k.go(['--timeout', '2000', *command])
            if drawn:
                if result['rc'] != 0:
                    failures.append(str(result))
            elif result['rc'] != 4 or 'still loading and has not been drawn' not in result['stderr']:
                failures.append('unpainted input must explain refusal: ' + str(result))
        if drawn:
            good(k, '--timeout', '1000', 'wait', 'text', 'Clicked')
        # Preserve actual page effects even if the engine returned a timeout.
        k.value('({button:document.querySelector("button").textContent,name:document.getElementById("name").value})')
        idle = k.go(['--timeout', '700', 'wait', 'network_idle'])
        if idle['rc'] != 5:
            failures.append('pending resource must prevent network idle: ' + str(idle))
        if k.value('document.getElementById("name").value') != ('Ada' if drawn else ''):
            failures.append('input effect disagrees with paint readiness')
    release.set()
    if loading:
        require(delivered.wait(2), 'resource did not deliver after release')
        end = time.monotonic() + 3
        ready = False
        while time.monotonic() < end:
            ready = k.value(RESOURCE[kind][2])
            if ready is True:
                break
            time.sleep(.03)
        require(ready is True, 'resource did not finish after release')
    require(json.loads(good(k, '--json', 'status')['stdout'])['loading'] is False, 'page did not finish')
    if later:
        # A second navigation replaces a still-loading document, without waiting
        # for the resource release, then close and kill remain usable.
        release.clear()
        good(k, '--timeout', '2500', 'goto', U + '/loading-script')
        good(k, 'goto', U + '/plain')
        good(k, 'close')
        good(k, 'kill')
    release.set()
    require(not failures, '; '.join(failures))


def deadline_navigation(k, operation, timeout):
    url = U + '/deadline-page'
    if operation in ('goto', 'tab-new'):
        good(k, 'open', U + '/plain')
    elif operation == 'reload':
        good(k, '--timeout', '2500', '--no-report', 'open', url)
    elif operation in ('back', 'forward'):
        good(k, 'open', U + '/plain')
        good(k, '--timeout', '2500', '--no-report', 'goto', U + '/deadline-history')
        good(k, 'back' if operation == 'forward' else 'goto', *([] if operation == 'forward' else [U + '/plain']))
    row = k.go(['--timeout', str(timeout), '--json', operation] + ([url] if operation in ('open', 'goto', 'tab-new') else []))
    require(row['rc'] == 0, 'navigation must succeed: ' + str(row))
    require(row['seconds'] < timeout / 1000, 'navigation missed client deadline: ' + str(row))
    loading = json.loads(good(k, '--json', 'status')['stdout'])['loading']
    require(type(loading) is bool, 'status loading must be boolean')
    require(json.loads(row['stdout'])['loading'] == loading, 'navigation loading disagrees with status: ' + str(row))
    if operation in ('back', 'forward'):
        require(k.value('document.querySelector("h1").textContent') == 'Report', 'history document is not readable')
    else:
        require(loading is True, 'new navigation lost loading')


def unpainted(k):
    opened = k.go(['--timeout', '3000', 'open', U + '/unpainted-css'])
    require(opened['rc'] in (0, 5), 'fixture did not navigate: ' + str(opened))
    require(json.loads(good(k, '--json', 'status')['stdout'])['loading'] is True, 'fixture must remain loading')
    failures = []
    for command in (['click', '#b'], ['fill', '#name', 'Ada'], ['hover', '#b'], ['type', 'Ada']):
        row = k.go(['--timeout', '2000', '--json', *command])
        reply = json.loads(row['stdout'])
        if row['rc'] != 4 or not all(text in reply.get('message', '') for text in ('still loading', 'has not been drawn', 'eval/read')) or row['seconds'] >= 1:
            failures.append(str(row))
    require(k.value('document.getElementById("name").value') == '', 'refused input changed page')
    require(not failures, 'unpainted input must promptly explain loading: ' + '; '.join(failures))


def painted(k):
    release.clear()
    armed.set()
    good(k, '--timeout', '3000', 'open', U + '/loading-image')
    require(json.loads(good(k, '--json', 'status')['stdout'])['loading'] is True, 'fixture must remain loading')
    good(k, '--timeout', '2000', 'click', 'button')
    good(k, '--timeout', '2000', 'fill', '#name', 'Ada')
    good(k, '--timeout', '2000', 'hover', 'button')
    good(k, '--timeout', '2000', 'type', '!')
    require(k.value('document.querySelector("button").textContent') == 'Clicked', 'painted click did not persist')
    require(k.value('document.getElementById("name").value') == 'Ada!', 'painted input did not persist')


def no_tab_after_failure(k):
    row = k.go(['--timeout', '2500', 'open', U + '/unpainted-script'])
    require(row['rc'] in (4, 5), 'head script must fail without a document: ' + str(row))
    require(json.loads(good(k, '--json', 'tabs')['stdout'])['tabs'] == [], 'failed open retained tab')
    row = k.go(['--timeout', '2000', '--json', 'click', '#b'])
    require(row['rc'] == 4 and json.loads(row['stdout'])['code'] == 'no_tab', 'missing immediate no_tab: ' + str(row))
    require(row['seconds'] < .5, 'no_tab used command deadline: ' + str(row))


def healthy(k):
    row = good(k, '--timeout', '2000', '--json', 'open', U + '/loading-healthy')
    require('still loading' not in row['stdout'], 'healthy page marked as still loading')
    require(k.value('window.resourceReady') is True, 'healthy resource was cut off')


def absent_document(k, path):
    row = k.go(['--timeout', '1500', 'open', U + path])
    require(row['rc'] in (4, 5), 'missing main document must fail with engine/client timeout: ' + str(row))
    row = good(k, '--json', 'tabs')
    require(json.loads(row['stdout'])['tabs'] == [], 'failed open retained a tab')


def disconnected(k, truncated=False):
    page = 'loading-role-truncated' if truncated else 'loading-role'
    good(k, 'open', U + '/' + page)
    if truncated:
        row = good(k, '--json', 'snapshot')
        require(json.loads(row['stdout'])['truncated'] is True, 'fixture did not produce a truncated scene')
    good(k, 'tab-new', U + '/plain')
    args = ['--tab', 'default', '--timeout', '0', '--no-report', 'check', 'role=checkbox[name="Late"]']
    process = launch(k, args)
    try:
        time.sleep(.15)
        require(process.poll() is None, 'role wait ended before cancellation')
        good(k, '--tab', 't1', 'eval', 'document.title')
        process.terminate()
        finish(k, process, args)
        row = k.go(['--tab', 'default', '--timeout', '700', 'eval', 'window.clicks'])
        require(row['rc'] == 0, 'departed role wait held the lane: ' + str(row))
        time.sleep(1.9)
        row = good(k, '--tab', 'default', 'eval', 'window.clicks')
        require(json.loads(row['stdout']) == 0, 'departed client clicked late target')
    finally:
        if process.poll() is None:
            process.terminate()
            finish(k, process, args)


def killed(k):
    good(k, 'open', U + '/plain')
    args = ['--timeout', '0', '--no-report', 'check', 'role=checkbox[name="Never"]']
    process = launch(k, args)
    try:
        time.sleep(.15)
        require(process.poll() is None, 'role wait ended before kill')
        good(k, 'kill')
        row = finish(k, process, args, timeout=3)
        require(row['rc'] != 0, 'role wait claimed success after session kill')
    finally:
        if process.poll() is None:
            process.terminate()
            finish(k, process, args)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', required=True)
    parser.add_argument('--output', type=pathlib.Path, required=True)
    parser.add_argument('--only', choices=['role', 'navigation', 'matrix', 'later', 'boundaries', 'deadlines', 'input'])
    parser.add_argument('--case', help='run one named case')
    parser.add_argument('--concurrency', type=int, choices=(1, 3), default=1)
    parser.add_argument('--timeout-ms', type=int, choices=(2500, 3000, 5000, 15000))
    parser.add_argument('--legacy', action='store_true', help='expect strict unsupported-engine failures')
    parser.add_argument('--pinned', action='store_true', help='mark the PINNED-only truncated-scene fixture as deferred')
    parser.add_argument('--resource', choices=list(RESOURCE))
    parser.add_argument('--default-timeout', action='store_true', help='exercise the default 15-second navigation wait')
    parser.add_argument('--text', action='store_true', help='assert human-readable navigation output')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    failed = False
    cases = []
    if args.only in (None, 'role'):
        cases += [('role-client-disconnected', disconnected), ('role-truncated-disconnected', lambda k: disconnected(k, True)), ('role-session-killed', killed)]
    if args.only in (None, 'navigation', 'boundaries'):
        cases += [('slow-healthy', healthy), ('main-before-headers', lambda k: absent_document(k, '/hang-before')), ('main-after-headers', lambda k: absent_document(k, '/hang-after'))]
    if args.only in (None, 'navigation', 'matrix'):
        for kind in ('image', 'script', 'stylesheet', 'iframe'):
            if args.resource and kind != args.resource:
                continue
            for operation in ('open', 'tab-new', 'goto', 'reload', 'back', 'forward'):
                if args.legacy and operation in ('back', 'forward'):
                    continue
                cases.append((operation + '-' + kind, lambda k, kind=kind, operation=operation: resource(k, kind, operation, not args.legacy, timeout='' if args.default_timeout else '2500', text=args.text)))
    if args.only in (None, 'navigation', 'later') and not args.legacy:
        for kind in RESOURCE:
            if not args.resource or args.resource == kind:
                cases.append(('later-' + kind, lambda k, kind=kind: resource(k, kind, later=True)))
    if args.only in (None, 'input'):
        cases.append(('no-tab-after-failure', no_tab_after_failure))
        if not args.legacy:
            cases += [('unpainted-input', unpainted), ('painted-loading-input', painted)]
    if args.only == 'deadlines' or (args.only is None and not args.legacy):
        for timeout in ([args.timeout_ms] if args.timeout_ms else (2500, 3000, 5000, 15000)):
            for operation in ('open', 'tab-new', 'goto', 'reload', 'back', 'forward'):
                cases.append((f'deadline-{operation}-{timeout}', lambda k, op=operation, ms=timeout: deadline_navigation(k, op, ms)))
    if args.case:
        cases = [(name, case) for name, case in cases if name == args.case]
        if not cases:
            parser.error('unknown case')
    def run_case(item):
        name, case = item
        with tempfile.TemporaryDirectory(prefix='bkl-', dir='/tmp') as directory:
            k = Driver('bkit', args.binary, directory)
            status, note = 'PASS', ''
            try:
                if args.pinned and name == 'role-truncated-disconnected':
                    status = 'DEFERRED'
                    note = 'PINNED exposes the transformed iframe as an ordinary node with truncated:false; this engine cannot establish the truncated-scene precondition.'
                else:
                    case(k)
            except Exception as exc:
                status, note = 'FAIL', str(exc)
            finally:
                release.set()
                armed.clear()
                k.stop()
            (args.output / (name + '.json')).write_text(json.dumps(dict(status=status, note=note, commands=k.log), indent=2))
            print(status + ': ' + name + ': ' + note, flush=True)
            return status in ('PASS', 'DEFERRED')
    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        outcomes = list(pool.map(run_case, cases))
    return int(not all(outcomes))


if __name__ == '__main__':
    raise SystemExit(main())
