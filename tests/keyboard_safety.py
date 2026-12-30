#!/usr/bin/env python3
"""ADR-0013 focus safety and system edit commands, through real bkit commands."""
import argparse
import json
import pathlib
import shutil
import tempfile

import load_gate
from engine_mode import MODE
from parallel import good, require
from parity import PAGES, Driver, U

PAGES['key-focus'] = '<input id=i oninput="document.querySelector(\'#j\').focus()"><input id=j>'
PAGES['key-replace'] = '<input id=i oninput="this.replaceWith(this.cloneNode(false))"><input id=j>'
PAGES['key-otp'] = '<div id=boxes></div><script>for(let n=0;n<6;n++){let i=document.createElement("input");i.id="i"+n;i.maxLength=1;i.oninput=()=>document.querySelector("#i"+(n+1))?.focus();boxes.append(i)}</script>'
PAGES['key-edit'] = '<input id=i><script>window.keys=[];document.addEventListener("keydown",e=>keys.push(e.key));window.preventEdit=false;document.addEventListener("keydown",e=>{if(preventEdit&&e.metaKey)e.preventDefault()})</script>'


def focus_moved(k, page):
    good(k, 'open', U + '/' + page)
    result = k.go(['--json', 'type', '#i', 'abcdef'])
    payload = json.loads(result['stdout'])
    require(result['rc'] == 4 and payload.get('code') == 'focus_moved', 'targeted typing did not stop with focus_moved: ' + str(result))
    require(payload.get('effect') == 'unknown', 'partial typing falsely reported no effect: ' + str(payload))
    message = payload.get('message', '')
    require('1' in message and 'type' in message and 'focus' in message.lower(), 'focus_moved omitted count and targetless-type advice: ' + message)
    require(k.value('document.querySelector("#j").value') == '', 'remaining text entered other field')
    if page == 'key-focus':
        require(k.value('document.querySelector("#i").value') == 'a', 'wrong remaining target value')
    else:
        require(k.value('document.querySelectorAll("input").length') == 2, 'replacement inserted or removed fields')
        require(k.value('document.querySelector("#i").value') == 'a', 'replacement did not preserve the first delivered key')


def otp(k):
    good(k, 'open', U + '/key-otp')
    good(k, 'click', '#i0')
    good(k, 'type', 'abcdef')
    require(k.value('Array.from(document.querySelectorAll("input"),i=>i.value)') == list('abcdef'), 'targetless typing did not follow OTP focus')


def editing(k):
    good(k, 'open', U + '/key-edit')
    good(k, 'fill', '#i', 'old value')
    good(k, 'click', '#i')
    good(k, 'press', 'Command+a')
    require(k.value('(()=>{const i=document.querySelector("#i");return [i.selectionStart,i.selectionEnd]})()') == [0, 9], 'Command+a did not select all')
    good(k, 'type', 'replacement')
    require(k.value('document.querySelector("#i").value') == 'replacement', 'selected text was not replaced')
    good(k, 'press', 'Command+z')
    undone = k.value('document.querySelector("#i").value')
    require(undone != 'replacement', 'Command+z had no edit effect')
    good(k, 'press', 'Shift+Command+z')
    require(k.value('document.querySelector("#i").value') == 'replacement', 'redo did not restore edit')
    good(k, 'eval', '(()=>{window.preventEdit=true;document.querySelector("#i").setSelectionRange(11,11);return true})()')
    good(k, 'press', 'Command+a')
    require(k.value('document.querySelector("#i").selectionStart') == 11, 'preventDefault did not suppress select-all')


def clipboard(k):
    good(k, 'open', U + '/key-edit')
    good(k, 'fill', '#i', 'private text')
    good(k, 'click', '#i')
    for key in ('Command+c', 'Command+x', 'Command+v'):
        good(k, 'eval', 'window.keys=[]')
        result = k.go(['--json', 'press', key])
        payload = json.loads(result['stdout'])
        require(result['rc'] == 4 and 'clipboard' in payload.get('message', '').lower(), 'clipboard combo not refused clearly: ' + str(result))
        require(payload.get('effect') == 'none', 'clipboard refusal did not guarantee pre-event rejection: ' + str(payload))
        require(k.value('window.keys') == [], 'clipboard shortcut dispatched keydown before refusal')
        require(k.value('document.querySelector("#i").value') == 'private text', 'clipboard shortcut changed field')


CASES = {'target-focus-theft': lambda k: focus_moved(k, 'key-focus'), 'target-replaced': lambda k: focus_moved(k, 'key-replace'), 'targetless-otp': otp, 'select-all-undo-redo': editing, 'clipboard-refused-before-events': clipboard}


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
        directory = tempfile.mkdtemp(prefix='bk-', dir='/tmp')
        k = Driver('bkit', args.binary, directory)
        row = {'scenario': name, 'engine': MODE, 'status': 'DEFERRED_FORK' if MODE == 'PINNED' else 'PASS', 'note': 'ADR-0013 real keyboard requires fork; PINNED legacy typing is covered by unchanged compatibility tests' if MODE == 'PINNED' else '', 'load_start': load_gate.full()}
        try:
            if MODE != 'PINNED':
                callback(k)
        except Exception as exc:
            row.update(status='FAIL', note=str(exc))
        finally:
            if MODE != 'PINNED':
                k.stop()
            row.update(commands=k.log, load_end=load_gate.full())
            rows.append(row)
            (args.output / (name + '.json')).write_text(json.dumps(row, indent=2))
            shutil.rmtree(directory, ignore_errors=True)
        print(row['status'] + ': ' + name + ': ' + row['note'], flush=True)
    (args.output / 'summary.json').write_text(json.dumps(rows, indent=2))
    print(MODE + ' counts: ' + str({s: sum(r['status'] == s for r in rows) for s in ('PASS', 'FAIL', 'DEFERRED_FORK')}))
    return int(any(r['status'] == 'FAIL' for r in rows))


if __name__ == '__main__':
    raise SystemExit(main())
