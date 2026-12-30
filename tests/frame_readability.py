#!/usr/bin/env python3
"""ADR-0022 amendment: unsupported transformed frames cannot hide the parent page."""
import argparse
import json
import pathlib
import shutil
import tempfile

import load_gate
from engine_mode import MODE
from parallel import good, require
from parity import OTHER, PAGES, Driver, U

PAGES['transform-child'] = '<p>SKIPPED_FRAME_TEXT</p><button id=b onclick="window.clicks++;parent.postMessage(\'count:\'+window.clicks,\'*\')">Skipped action</button><script>window.clicks=0;onmessage=e=>{if(e.data===\'count\')parent.postMessage(\'count:\'+window.clicks,\'*\')}</script>'


def transformed(k, origin, transform):
    page = 'transform-' + ('same' if origin == U else 'cross') + ('-scale' if transform.startswith('scale') else '-rotate')
    PAGES[page] = '<h1>Parent stays readable</h1><button id=local onclick="window.localClicks++">Parent action</button><div id=o>waiting</div><iframe src="' + origin + '/transform-child" style="transform:' + transform + '"></iframe><script>window.localClicks=0;onmessage=e=>{if(typeof e.data===\'string\')o.textContent=e.data}</script>'
    good(k, 'open', U + '/' + page)
    snapshot = good(k, 'snapshot')['stdout']
    require('Parent stays readable' in snapshot and 'Parent action' in snapshot, 'transformed iframe hid parent scene: ' + snapshot)
    good(k, 'click', 'role=button[name="Parent action"]')
    require(k.value('window.localClicks') == 1, 'parent action was blocked by unsupported iframe')
    found = k.go(['--json', 'find', 'SKIPPED_FRAME_TEXT'])
    skipped = 'SKIPPED_FRAME_TEXT' not in snapshot
    if skipped:
        require(found['rc'] == 7 and json.loads(found['stdout']).get('code') == 'incomplete', 'skipped-frame text search claimed complete absence: ' + str(found))
        action = k.go(['--timeout', '2000', '--json', 'click', 'role=button[name="Skipped action"]'])
        payload = json.loads(action['stdout'])
        require(action['rc'] != 0 and payload.get('effect') == 'none', 'click into skipped frame was not rejected safely: ' + str(action))
    else:
        require(found['rc'] == 0 and 'SKIPPED_FRAME_TEXT' in found['stdout'], 'readable frame text was lost by search: ' + str(found))
    good(k, 'eval', "document.querySelector('iframe').contentWindow.postMessage('count','*')")
    good(k, 'wait', 'text', 'count:0')
    require(k.value('document.querySelector("#o").textContent') == 'count:0', 'frame received an unintended click')
    return 'skipped' if skipped else 'readable'


CASES = {'same-origin-scaled': lambda k: transformed(k, U, 'scale(.8)'), 'same-origin-rotated': lambda k: transformed(k, U, 'rotate(12deg)'), 'cross-origin-scaled': lambda k: transformed(k, OTHER, 'scale(.8)'), 'cross-origin-rotated': lambda k: transformed(k, OTHER, 'rotate(12deg)')}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', required=True)
    parser.add_argument('--output', type=pathlib.Path, required=True)
    parser.add_argument('--only', choices=CASES)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, callback in CASES.items():
        if args.only and args.only != name:
            continue
        directory = tempfile.mkdtemp(prefix='fr-', dir='/tmp')
        k = Driver('bkit', args.binary, directory)
        row = {'scenario': name, 'engine': MODE, 'status': 'PASS', 'note': '', 'load_start': load_gate.full()}
        try:
            row['frame_result'] = callback(k)
        except Exception as exc:
            row.update(status='FAIL', note=str(exc))
        finally:
            k.stop()
            row.update(commands=k.log, load_end=load_gate.full())
            rows.append(row)
            (args.output / (name + '.json')).write_text(json.dumps(row, indent=2))
            shutil.rmtree(directory, ignore_errors=True)
        print(row['status'] + ': ' + name + ': ' + row['note'], flush=True)
    (args.output / 'summary.json').write_text(json.dumps(rows, indent=2))
    print(MODE + ' counts: ' + str({s: sum(r['status'] == s for r in rows) for s in ('PASS', 'FAIL')}))
    return int(any(r['status'] != 'PASS' for r in rows))


if __name__ == '__main__':
    raise SystemExit(main())
