#!/usr/bin/env python3
"""Terminal/script parity for every ordinary browser command with file input/output."""
import json
import pathlib
import shlex

from engine_mode import MODE
from evidence import decode, run_cases
from parallel import good, require
from parity import PAGES, Driver, Receipt, U, png_size

PAGES['file-page'] = '<h1>FILE_PARITY</h1><input id=f type=file multiple onchange="o.textContent=Array.from(this.files,f=>f.name).join(\',\')"><div id=o>ready</div>'


def execute(k: Driver, commands, scripted: bool) -> Receipt:
    if not scripted:
        rows = []
        for args in commands:
            row = k.go(list(map(str, args)))
            rows.append(row)
            if row['rc']:
                return row
        if not rows:
            raise ValueError('empty file command sequence')
        return rows[-1]
    script = k.d / ('commands-' + str(len(k.log)) + '.bkit')
    script.write_text('\n'.join(shlex.join(list(map(str, args))) for args in commands) + '\n')
    return k.go(['run', str(script)])


def same_result(terminal, script, expected=0):
    require(terminal is not None and script is not None, 'missing command receipts')
    require(terminal['rc'] == script['rc'] == expected, 'terminal/script exit mismatch: ' + str([terminal, script]))


def find_output(k):
    good(k, 'open', U + '/file-page')
    paths = [k.d / 'terminal find.txt', k.d / 'script find.txt']
    results = [execute(k, [['find', 'FILE_PARITY', '--filename', path]], scripted) for path, scripted in zip(paths, (False, True), strict=True)]
    same_result(results[0], results[1])
    require(all(p.is_file() and 'FILE_PARITY' in p.read_text() for p in paths), 'find --filename claimed success without writing output')
    require(paths[0].read_bytes() == paths[1].read_bytes(), 'find file contents differ between terminal and script')
    original = paths[0].read_bytes()
    same_result(execute(k, [['find', 'FILE_PARITY', '--filename', paths[0]]], False), execute(k, [['find', 'FILE_PARITY', '--filename', paths[0]]], True), 2)
    require(paths[0].read_bytes() == original, 'find overwrote an existing result')


def screenshot_output(k):
    good(k, 'open', U + '/file-page')
    paths = [k.d / 'terminal shot.png', k.d / 'script shot.png']
    results = [execute(k, [['screenshot', '--filename', path]], scripted) for path, scripted in zip(paths, (False, True), strict=True)]
    same_result(results[0], results[1])
    sizes = [png_size(path) for path in paths]
    require(sizes[0] == sizes[1] and all(n > 0 for n in sizes[0]), 'script screenshot missing or dimensions differ')
    saved = paths[0].read_bytes()
    same_result(execute(k, [['screenshot', '--filename', paths[0]]], False), execute(k, [['screenshot', '--filename', paths[0]]], True), 2)
    require(paths[0].read_bytes() == saved, 'screenshot overwrote existing output')


def pdf_output(k):
    good(k, 'open', U + '/file-page')
    paths = [k.d / 'terminal document.pdf', k.d / 'script document.pdf']
    results = [execute(k, [['pdf', path]], scripted) for path, scripted in zip(paths, (False, True), strict=True)]
    same_result(results[0], results[1], expected=4 if MODE == 'PINNED' else 0)
    if MODE != 'PINNED':
        require(all(p.read_bytes().startswith(b'%PDF') for p in paths), 'script PDF did not contain PDF bytes')
        before = paths[0].read_bytes()
        terminal = execute(k, [['pdf', paths[0]]], False)
        scripted = execute(k, [['pdf', paths[0]]], True)
        require(terminal['rc'] == scripted['rc'] != 0 and paths[0].read_bytes() == before, 'PDF overwrite refusal differs between surfaces')


def state_io(k):
    good(k, 'open', U + '/login')
    good(k, 'eval', 'window[["local","Storage"].join("")].setItem("parity-key","stored")')
    paths = [k.d / 'terminal state.json', k.d / 'script state.json']
    results = [execute(k, [['state-save', path]], scripted) for path, scripted in zip(paths, (False, True), strict=True)]
    same_result(results[0], results[1], expected=4 if MODE == 'PINNED' else 0)
    if MODE == 'PINNED':
        return
    require(json.loads(paths[0].read_text()) == json.loads(paths[1].read_text()), 'state-save payloads differ')
    require(all(p.stat().st_mode & 0o077 == 0 for p in paths), 'state file permissions differ')
    for path, scripted in zip(paths, (False, True), strict=True):
        good(k, 'goto', U + '/logout')
        good(k, 'eval', 'window[["local","Storage"].join("")].clear()')
        result = execute(k, [['state-load', path]], scripted)
        require(result is not None and result['rc'] == 0, 'state-load surface failed: ' + str(result))
        good(k, 'goto', U + '/me')
        require(k.value('document.querySelector("#o").textContent') == 'user' and k.value('window[["local","Storage"].join("")].getItem("parity-key")') == 'stored', 'script/terminal state-load did not restore actual state')
    saved = paths[0].read_bytes()
    terminal = execute(k, [['state-save', paths[0]]], False)
    scripted = execute(k, [['state-save', paths[0]]], True)
    require(terminal is not None and scripted is not None and terminal['rc'] == scripted['rc'] != 0 and paths[0].read_bytes() == saved, 'state-save overwrite parity failed')
    broken = k.d / 'broken.json'
    broken.write_text('{broken')
    terminal = execute(k, [['state-load', broken]], False)
    scripted = execute(k, [['state-load', broken]], True)
    require(terminal is not None and scripted is not None and terminal['rc'] == scripted['rc'] != 0, 'damaged state-load parity failed')


def upload_input(k):
    one, two = k.d / 'one.txt', k.d / 'two.txt'
    one.write_text('one')
    two.write_text('two')
    good(k, 'open', U + '/file-page', '--upload-root', str(k.d), '--lock-origin', U)
    paths = ['one.txt'] if MODE == 'PINNED' else [str(one), str(two)]
    values = []
    results = []
    for scripted in (False, True):
        results.append(execute(k, [['upload', '#f', *paths]], scripted))
        values.append(k.value('Array.from(document.querySelector("#f").files,f=>f.name)'))
    same_result(results[0], results[1])
    require(values == [['one.txt'], ['one.txt']] if MODE == 'PINNED' else values == [['one.txt', 'two.txt'], ['one.txt', 'two.txt']], 'script upload file contents differ: ' + str(values))
    require(one.read_text() == 'one' and two.read_text() == 'two', 'upload modified its input files')


def route_file_input(k):
    good(k, 'open', U + '/file-page')
    path = k.d / 'mock body.txt'
    path.write_text('FILE_RESPONSE')
    results = []
    for scripted in (False, True):
        result = execute(k, [['route', '**/api', '--body-file', path, '--status', '203']], scripted)
        results.append(result)
        if MODE != 'PINNED':
            require(k.value("fetch('/api',{method:'POST'}).then(async r=>[r.status,await r.text()])") == [203, 'FILE_RESPONSE'], 'script body-file not read')
            good(k, 'unroute')
    same_result(results[0], results[1], expected=4 if MODE == 'PINNED' else 0)
    require(path.read_text() == 'FILE_RESPONSE', 'route changed input body file')


def video_output(k):
    good(k, 'open', U + '/file-page')
    paths = [k.d / 'terminal-video.mp4', k.d / 'script-video.mp4']
    results = []
    for path, scripted in zip(paths, (False, True), strict=True):
        commands = [['video-start', path]] if MODE == 'PINNED' else [['video-start', path], ['eval', 'new Promise(r=>setTimeout(()=>r(true),200))'], ['video-stop']]
        results.append(execute(k, commands, scripted))
    same_result(results[0], results[1], expected=4 if MODE == 'PINNED' else 0)
    if MODE != 'PINNED':
        for path in paths:
            decode(path)
            require(path.stat().st_mode & 0o077 == 0 and pathlib.Path(str(path) + '.timeline.jsonl').exists(), 'video/timeline parity failed')


def trace_output(k):
    good(k, 'open', U + '/file-page')
    paths = [k.d / 'terminal-trace', k.d / 'script-trace']
    results = []
    for path, scripted in zip(paths, (False, True), strict=True):
        commands = [['trace-start', path]] if MODE == 'PINNED' else [['trace-start', path], ['eval', 'console.error("file-parity-console")'], ['trace-stop']]
        results.append(execute(k, commands, scripted))
    same_result(results[0], results[1], expected=4 if MODE == 'PINNED' else 0)
    if MODE != 'PINNED':
        for path in paths:
            require((path / 'timeline.jsonl').exists() and list(path.glob('step-*.png')) and 'file-parity-console' in (path / 'console.json').read_text() and (path / 'requests.json').exists(), 'script trace folder missing actual artifacts')


def local_root_input(k):
    root = k.d / 'local root'
    root.mkdir()
    (root / 'index.html').write_text('<h1>FILE_PARITY_LOCAL</h1>')
    results = []
    for scripted in (False, True):
        results.append(execute(k, [['open', 'kit://app/index.html', '--root', root]], scripted))
        require(k.value('document.querySelector("h1").textContent') == 'FILE_PARITY_LOCAL', 'local root file not read')
    same_result(results[0], results[1])


def download_directory_output(k):
    observed = []
    for name, scripted in (('terminal', False), ('script', True)):
        directory = k.d / (name + '-downloads')
        directory.mkdir()
        existing = directory / '1-r.csv'
        existing.write_text('KEEP EXISTING')
        result = execute(k, [['open', U + '/dl', '--download-dir', directory], ['click', '#b']], scripted)
        require(result['rc'] == 0, 'download directory command failed: ' + str(result))
        listing = json.loads(good(k, '--json', 'downloads')['stdout'])['downloads']
        require(len(listing) == 1 and listing[0]['status'] == 'finished', 'download not tracked')
        path = pathlib.Path(listing[0]['path'])
        require(path.parent.resolve() == directory.resolve() and path.read_bytes() == b'a,b\n1,2\n', 'script downloaded file missing or wrong bytes')
        require(existing.read_text() == 'KEEP EXISTING', 'download overwrote existing named file')
        observed.append(path.read_bytes())
        k.stop()
    require(observed[0] == observed[1], 'terminal/script download bytes differ')


CASES = {'download-directory-output': download_directory_output, 'find-filename-output': find_output, 'screenshot-output': screenshot_output, 'pdf-output': pdf_output, 'state-save-and-load-files': state_io, 'upload-input-files': upload_input, 'route-body-file-input': route_file_input, 'video-and-timeline-output': video_output, 'trace-directory-output': trace_output, 'local-root-file-input': local_root_input}


if __name__ == '__main__':
    raise SystemExit(run_cases(CASES, __doc__))
