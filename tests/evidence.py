#!/usr/bin/env python3
"""ADR-0015: decoded video positions, overlays, lifecycle, trace, and privacy."""
import argparse
import json
import pathlib
import secrets
import shutil
import subprocess
import tempfile

import load_gate
from engine_mode import MODE
from parallel import good, require
from parity import PAGES, Driver, U

PAGES['proof-motion'] = '<style>body{margin:0}#m{width:60px;height:60px;background:red;animation:move 1s infinite alternate linear}#alpha{position:absolute;top:100px;left:0;width:60px;height:60px;background:blue;animation:fade 1s infinite alternate linear}@keyframes move{to{transform:translateX(450px)}}@keyframes fade{from{opacity:.1}to{opacity:1}}</style><div id=m></div><div id=alpha></div>'
PAGES['proof-static'] = '<style>body{margin:0}#b{position:absolute;left:100px;top:100px;width:100px;height:50px;background:blue}</style><button id=b onclick="window.hits=(window.hits||0)+1">Static</button>'
PAGES['proof-form'] = '<button id=b onclick="o.textContent=\'done\'">Go</button><div id=o>ready</div><input id=i><input id=p><script>p.type=["pass","word"].join("")</script>'


def refused(k, *args):
    row = k.go(['--json', *map(str, args)])
    payload = json.loads(row['stdout'])
    require(row['rc'] == 4 and payload.get('code') == 'unsupported_backend', 'missing evidence capability was not explicitly refused: ' + str(row))
    return row


def decode(path):
    source = pathlib.Path(__file__).with_name('video_positions.swift')
    result = subprocess.run(['swift', str(source), str(path)], capture_output=True, text=True, timeout=45)
    require(result.returncode == 0, 'decoder failed: ' + result.stderr)
    rows = [json.loads(line) for line in result.stdout.splitlines() if line.startswith('{')]
    require(len(rows) == 1 and rows[0]['frames'] > 0, 'video did not decode real frames')
    path.with_suffix(path.suffix + '.decode.json').write_text(json.dumps(rows[0], indent=2))
    return rows[0]


def wait_recording(k, milliseconds=1400):
    good(k, 'eval', 'new Promise(r=>setTimeout(()=>r(true),' + str(milliseconds) + '))')


def motion(k):
    good(k, 'open', U + '/proof-motion', '--width', '640', '--height', '240')
    path = k.d / 'motion.mp4'
    if MODE == 'PINNED':
        refused(k, 'video-start', path)
        return
    good(k, 'video-start', str(path))
    wait_recording(k)
    good(k, 'video-stop')
    report = decode(path)
    positions = [x for x in report['redPositions'] if x >= 0]
    require(len(positions) >= 10 and len(set(positions)) >= 8 and max(positions) - min(positions) > 100, 'CSS transform position froze: ' + str(positions))
    opacity = report['opacitySamples']
    require(max(opacity) - min(opacity) > 60, 'CSS opacity froze: ' + str(opacity))
    require(path.stat().st_mode & 0o077 == 0, 'video permissions not private')


def overlays(k):
    good(k, 'open', U + '/proof-static', '--width', '400', '--height', '240')
    path = k.d / 'overlay.mp4'
    if MODE == 'PINNED':
        refused(k, 'mark', '#b')
        refused(k, 'pointer', 'on')
        return
    before = k.value('document.documentElement.outerHTML')
    good(k, 'video-start', str(path))
    good(k, 'mark', '#b')
    good(k, 'pointer', 'on')
    good(k, 'click', '#b')
    wait_recording(k, 300)
    good(k, 'video-stop')
    require(k.value('document.documentElement.outerHTML') == before, 'evidence overlay changed page DOM')
    report = decode(path)
    require(sum(n > 100 for n in report['redPixelCounts']) >= 2, 'decoded frames did not contain red overlays')
    timeline = [json.loads(line) for line in pathlib.Path(str(path) + '.timeline.jsonl').read_text().splitlines()]
    require(any(row.get('box') is not None and row.get('command', '').startswith('click') for row in timeline), 'timeline missing click target box')
    require(all('result' in row and isinstance(row.get('time_ms'), int) for row in timeline), 'timeline missing time/result')


def lifecycle(k):
    good(k, 'open', U + '/proof-static')
    if MODE == 'PINNED':
        refused(k, 'video-stop')
        return
    for command in ('close', 'kill'):
        path = k.d / (command + '.mp4')
        good(k, 'video-start', str(path))
        wait_recording(k, 200)
        good(k, command)
        require(path.stat().st_mode & 0o077 == 0, command + ' final video permissions')
        decode(path)
        good(k, 'open', U + '/proof-static')
    path = k.d / 'static.mp4'
    good(k, 'eval', 'document.querySelector("#b").focus()')
    good(k, 'video-start', str(path))
    good(k, 'click', '#b')
    wait_recording(k, 200)
    result = json.loads(good(k, '--json', 'video-stop')['stdout'])
    require(result.get('changedFrames') == 0 and 'identical' in result.get('warning', ''), 'static recording omitted identical-frames warning: ' + str(result))
    positions = decode(path)
    require(len(set(positions['redPositions'])) == 1, 'static decoder detected unexpected motion')


def never_overwrite(k):
    good(k, 'open', U + '/proof-static')
    if MODE == 'PINNED':
        refused(k, 'trace-start', k.d / 'trace')
        refused(k, 'trace-stop')
        return
    video = k.d / 'exists.mp4'
    video.write_bytes(b'KEEP VIDEO')
    result = k.go(['video-start', str(video)])
    require(result['rc'] == 2 and video.read_bytes() == b'KEEP VIDEO', 'video overwritten')
    target = k.d / 'new.mp4'
    timeline = pathlib.Path(str(target) + '.timeline.jsonl')
    timeline.write_text('KEEP TIMELINE')
    result = k.go(['video-start', str(target)])
    require(result['rc'] == 2 and not target.exists() and timeline.read_text() == 'KEEP TIMELINE', 'timeline overwritten')
    directory = k.d / 'existing-trace'
    directory.mkdir()
    marker = directory / 'keep'
    marker.write_text('KEEP TRACE')
    result = k.go(['trace-start', str(directory)])
    require(result['rc'] == 2 and marker.read_text() == 'KEEP TRACE', 'trace overwritten')


def trace_and_secrets(k):
    good(k, 'open', U + '/proof-form')
    directory = k.d / 'trace'
    if MODE == 'PINNED':
        refused(k, 'trace-start', directory)
        return
    secret = 'PRIVATE_TRACE_' + secrets.token_hex(12)
    k.env['QA_TRACE_SECRET'] = secret
    good(k, 'trace-start', str(directory))
    good(k, 'eval', 'console.error("trace-console")')
    good(k, 'click', '#b')
    good(k, 'fill', '#p', '--env', 'QA_TRACE_SECRET')
    good(k, 'fill', '#i', '--env', 'QA_TRACE_SECRET')
    good(k, 'trace-stop')
    rows = [json.loads(line) for line in (directory / 'timeline.jsonl').read_text().splitlines()]
    require(rows and any(row.get('box') is not None for row in rows), 'trace timeline missing target boxes')
    require((directory / 'console.json').exists() and (directory / 'requests.json').exists(), 'trace omitted console/requests')
    pngs = list(directory.glob('step-*.png'))
    omissions = [p for p in directory.glob('step-*.json') if 'screenshot_omitted' in p.read_text()]
    require(pngs and omissions, 'safe screenshots or secret omission receipts missing')
    steps = [row for row in rows if not str(row.get('result', '')).startswith('screenshot omitted:')]
    numbers = sorted(int(path.stem.split('-')[1]) for path in pngs + omissions)
    require(numbers == list(range(len(steps))), 'trace step images/omissions are missing, duplicated or noncontiguous')
    require(sum(str(row.get('result', '')).startswith('screenshot omitted:') for row in rows) == len(omissions), 'omission receipts are absent from trace timeline')
    for path in directory.rglob('*'):
        if path.is_file() and path.suffix != '.png':
            require(secret.encode() not in path.read_bytes(), 'trace leaked environment value: ' + str(path))
    video = k.d / 'secret-warning.mp4'
    good(k, 'goto', U + '/proof-form')
    good(k, 'video-start', str(video))
    good(k, 'fill', '#p', '--env', 'QA_TRACE_SECRET')
    warned = good(k, 'fill', '#i', '--env', 'QA_TRACE_SECRET')
    require('warning' in warned['stdout'].lower() and 'visible' in warned['stdout'].lower(), 'recording visible environment input omitted warning')
    good(k, 'video-stop')
    timeline = pathlib.Path(str(video) + '.timeline.jsonl').read_text()
    require(secret not in timeline and '***' in timeline, 'video timeline did not redact sensitive input')


CASES = {'decoded-transform-and-opacity': motion, 'overlay-and-timeline': overlays, 'close-kill-static-warning': lifecycle, 'never-overwrite-evidence': never_overwrite, 'trace-and-secret-pixels': trace_and_secrets}


def run_cases(cases, description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument('--binary', required=True)
    parser.add_argument('--output', type=pathlib.Path, required=True)
    parser.add_argument('--only', choices=cases)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    rows = []
    for name, callback in cases.items():
        if args.only and args.only != name:
            continue
        directory = tempfile.mkdtemp(prefix='be-', dir='/tmp')
        k = Driver('bkit', args.binary, directory)
        row = {'scenario': name, 'engine': MODE, 'status': 'PASS', 'note': '', 'load_start': load_gate.full()}
        try:
            callback(k)
        except Exception as exc:
            row.update(status='FAIL', note=str(exc))
        finally:
            k.stop()
            row.update(commands=k.log, load_end=load_gate.full())
            artifacts = args.output / name / 'artifacts'
            artifacts.mkdir(parents=True, exist_ok=True)
            for path in k.d.iterdir():
                if path.name == 'sessions':
                    continue
                target = artifacts / path.name
                if path.is_dir():
                    shutil.copytree(path, target, dirs_exist_ok=True)
                else:
                    shutil.copy2(path, target)
            rows.append(row)
            (args.output / (name + '.json')).write_text(json.dumps(row, indent=2))
            shutil.rmtree(directory, ignore_errors=True)
        print(row['status'] + ': ' + name + ': ' + row['note'], flush=True)
    (args.output / 'summary.json').write_text(json.dumps(rows, indent=2))
    print(MODE + ' counts: ' + str({s: sum(r['status'] == s for r in rows) for s in ('PASS', 'FAIL')}))
    return int(any(r['status'] != 'PASS' for r in rows))


if __name__ == '__main__':
    raise SystemExit(run_cases(CASES, __doc__))
