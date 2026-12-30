#!/usr/bin/env python3
"""ADR-0013/0014/0020 real command contracts; pinned refusals stay explicit."""
import argparse
import json
import pathlib
import re
import secrets
import shutil
import socket
import ssl
import subprocess
import tempfile
import threading

import load_gate
from engine_mode import MODE
from parallel import good, require
from parity import OTHER, PAGES, Driver, H, S, U, png_size

PAGES['net-big'] = 'z' * 6000
PAGES['frame-form'] = '<button onclick="window.duplicateClicks++">Duplicate</button><iframe src="' + OTHER + '/frame-input"></iframe><div id=o>waiting</div><script>window.duplicateClicks=0;onmessage=e=>{if(typeof e.data==="string")o.textContent=e.data}</script>'
PAGES['frame-input'] = '''<label>Frame input<input id=i></label><p>FRAME_ONLY_TEXT</p><button onclick="parent.postMessage('duplicate-clicked','*')">Duplicate</button><button id=b onclick="window.clicks++;parent.postMessage('clicked:'+this.textContent,'*')">Delete Budi</button><script>window.clicks=0;onmessage=e=>{if(e.data==='rename'){b.textContent='Delete Siti';parent.postMessage('renamed','*')}if(e.data==='count')parent.postMessage('count:'+window.clicks,'*')}</script>'''
PAGES['step5'] = '''<input id=i><input id=f type=file multiple onchange="o.textContent=[...this.files].map(f=>f.name).join(',')"><div id=o>ready</div><button id=b onclick="o.textContent=String(prompt('qa prompt','old'))">Prompt</button><div id=e style="width:80px;height:40px;background:red">crop</div>'''


def capability(k, args, needed):
    result = k.go(['--json', *args])
    if MODE == 'PINNED':
        require(result['rc'] == 4, 'missing capability must exit 4: ' + str(result))
        payload = json.loads(result['stdout'])
        require(payload.get('code') == 'unsupported_backend', 'missing capability not refused explicitly: ' + str(result))
        require(needed.lower() in payload.get('message', '').lower(), 'refusal omitted required capability: ' + str(result))
        return False
    require(result['rc'] == 0, str(result))
    return True


def keyboard(k):
    good(k, 'open', U + '/keys')
    good(k, 'click', '#i')
    if capability(k, ['press', 'a'], 'key'):
        good(k, 'press', 'Shift+b')
        require(k.value('document.querySelector("#i").value') == 'aB', 'real key/combo value incorrect')
        require(k.value('document.querySelector("#o").textContent').startswith('a,'), 'keydown absent')
        good(k, 'fill', '#i', 'replaced')
        require(k.value('document.querySelector("#i").value') == 'replaced', 'fill did not replace')


def held_dialog(k):
    if not capability(k, ['open', U + '/step5', '--hold-dialogs'], 'dialog'):
        return
    action = good(k, 'click', '#b')
    require('qa prompt' in action['stdout'], 'action omitted held dialog')
    blocked = k.go(['snapshot'])
    require(blocked['rc'] != 0 and 'qa prompt' in blocked['stdout'] + blocked['stderr'], 'blocked command omitted held dialog')
    good(k, 'dialog-accept', 'accepted')
    require(k.value('document.querySelector("#o").textContent') == 'accepted', 'prompt answer not applied')
    good(k, 'click', '#b')
    good(k, 'dialog-dismiss')
    require(k.value('document.querySelector("#o").textContent') == 'null', 'prompt not dismissed')


def capture(k):
    good(k, 'open', U + '/step5')
    path = k.d / 'crop.png'
    if capability(k, ['screenshot', '#e', '--filename', str(path)], 'capture'):
        require(png_size(path) == (80, 40), 'element screenshot dimensions incorrect')
        good(k, 'pdf', str(k.d / 'page.pdf'))
        require((k.d / 'page.pdf').read_bytes().startswith(b'%PDF'), 'PDF bytes missing')
        good(k, 'set-media', 'print')
        require(k.value("matchMedia('print').matches") is True, 'print media not applied')


def state(k):
    good(k, 'open', U + '/login')
    good(k, 'eval', "localStorage.setItem('qa-state','private-value')")
    good(k, 'tab-new', OTHER + '/plain')
    good(k, 'eval', "localStorage.setItem('qa-other','closed-origin-value')")
    good(k, 'close')
    good(k, 'tab-select', 'default')
    path = k.d / 'state.json'
    result = k.go(['--json', 'state-save', str(path)])
    if MODE == 'PINNED' and result['rc']:
        require(result['rc'] == 4 and json.loads(result['stdout']).get('code') == 'unsupported_backend', 'state-save refusal not explicit: ' + str(result))
        return
    require(result['rc'] == 0, str(result))
    require(path.stat().st_mode & 0o077 == 0, 'state file not private')
    saved = path.read_bytes()
    duplicate = k.go(['state-save', str(path)])
    require(duplicate['rc'] != 0 and path.read_bytes() == saved, 'state-save overwrote existing file')
    good(k, 'goto', U + '/logout')
    good(k, 'eval', 'localStorage.clear()')
    good(k, 'tab-new', OTHER + '/plain')
    good(k, 'eval', 'localStorage.clear()')
    good(k, 'close')
    good(k, 'tab-select', 'default')
    damaged = k.d / 'damaged.json'
    data = json.loads(saved)
    require({U, OTHER}.issubset({item['origin'] for item in data['origins']}), 'closed origin missing from state')
    # A valid first origin followed by a damaged last origin must not partially apply.
    data['origins'][-1]['localStorage']['invalid-value'] = []
    damaged.write_text(json.dumps(data))
    damaged.chmod(0o600)  # Keep the damaged-content check independent of the private-mode check.
    result = k.go(['state-load', str(damaged)])
    require(result['rc'] != 0, 'damaged state accepted')
    require(k.value("localStorage.getItem('qa-state')") is None, 'damaged state changed storage')
    # ADR-0014 amendment: state-load refuses group/other-readable files and changes nothing.
    path.chmod(0o644)
    result = k.go(['--json', 'state-load', str(path)])
    require(result['rc'] != 0 and json.loads(result['stdout']).get('code') == 'usage', 'group/other-readable state was accepted: ' + str(result))
    require(k.value("localStorage.getItem('qa-state')") is None, 'insecure state changed storage')
    path.chmod(0o600)
    if not capability(k, ['state-load', str(path)], 'cookie'):
        return
    good(k, 'goto', U + '/me')
    require(k.value('document.querySelector("#o").textContent') == 'user', 'HttpOnly login not restored')
    require(k.value("localStorage.getItem('qa-state')") == 'private-value', 'localStorage not restored')
    good(k, 'tab-new', OTHER + '/plain')
    require(k.value("localStorage.getItem('qa-other')") == 'closed-origin-value', 'closed origin storage not restored')
    require(all('private-value' not in r['stdout'] + r['stderr'] for r in k.log if 'eval' not in r['args']), 'state value printed')
    logs = list((k.d / 'sessions').rglob('daemon.log'))
    require(all('private-value' not in p.read_text() and 'closed-origin-value' not in p.read_text() for p in logs), 'state value logged')


def upload(k):
    good(k, 'open', U + '/step5')
    paths = [k.d / 'one.txt', k.d / 'two.txt']
    for path in paths:
        path.write_text(path.name)
    if capability(k, ['upload', '#f', *map(str, paths)], 'upload'):
        require(k.value('document.querySelector("#o").textContent') == 'one.txt,two.txt', 'multiple file upload incorrect')


def frames(k):
    good(k, 'open', U + '/frame-form')
    snapshot = good(k, 'snapshot')['stdout']
    if MODE == 'PINNED':
        # ADR-0018: an ordinary missing role target carries no cross-frame intent.
        # Preserve PINNED's safe rejection and disclose incomplete frame search.
        result = k.go(['--json', 'click', 'role=button[name="Delete Budi"]'])
        payload = json.loads(result['stdout'])
        require(result['rc'] == 4 and payload.get('effect') == 'none', 'PINNED cross-frame role action was not safely rejected: ' + str(result))
        good(k, 'eval', "document.querySelector('iframe').contentWindow.postMessage('count','*')")
        good(k, 'wait', 'text', 'count:0')
        require(k.value('document.querySelector("#o").textContent') == 'count:0', 'PINNED cross-frame button received a click')
        missing = k.go(['--json', 'find', 'FRAME_ONLY_TEXT'])
        require(missing['rc'] == 7 and json.loads(missing['stdout']).get('code') == 'incomplete', 'PINNED frame-only text search claimed absence: ' + str(missing))
        return
    # Role resolution must reach the child frame, not just ref-based dispatch.
    good(k, 'click', 'role=button[name="Delete Budi"]')
    require(k.value('document.querySelector("#o").textContent') == 'clicked:Delete Budi', 'cross-origin role click did not reach child')
    ambiguous = k.go(['--json', 'click', 'role=button[name="Duplicate"]'])
    require(ambiguous['rc'] == 4 and json.loads(ambiguous['stdout']).get('code') == 'ambiguous_target', 'same role/name across root and frame was not ambiguous: ' + str(ambiguous))
    require(k.value('window.duplicateClicks') == 0 and k.value('document.querySelector("#o").textContent') != 'duplicate-clicked', 'ambiguous cross-frame role click reached a button')
    snapshot = good(k, 'snapshot')['stdout']
    input_ref = re.search(r'(e\d+) textbox "Frame input"', snapshot)
    button_ref = re.search(r'(e\d+) button "Delete Budi"', snapshot)
    require(input_ref is not None and button_ref is not None, 'cross-origin refs absent: ' + snapshot)
    assert input_ref is not None and button_ref is not None
    good(k, 'read', input_ref.group(1))
    good(k, 'fill', input_ref.group(1), 'frame-filled')
    value = good(k, 'read', input_ref.group(1))['stdout']
    require('frame-filled' in value, 'cross-origin read/fill lost identity or value: ' + value)
    good(k, 'eval', "document.querySelector('iframe').contentWindow.postMessage('rename','*')")
    good(k, 'wait', 'text', 'renamed')
    result = k.go(['--json', 'click', button_ref.group(1)])
    require(result['rc'] == 6 and json.loads(result['stdout']).get('code') == 'stale_ref', 'renamed cross-frame button was not rejected: ' + str(result))
    require(k.value('document.querySelector("#o").textContent') == 'renamed', 'wrong cross-frame button clicked')


def requests(k):
    good(k, 'open', U + '/plain')
    good(k, 'eval', "(async()=>{await fetch('/api',{method:'POST',headers:{'X-QA':'fetch'},body:'qa-fetch-body'}).then(r=>r.text());await new Promise((resolve,reject)=>{let x=new XMLHttpRequest();x.open('POST','/api');x.setRequestHeader('X-QA','xhr');x.onload=resolve;x.onerror=reject;x.send('qa-xhr-body')});await fetch('/net-big').then(r=>r.text());await fetch('/api',{method:'POST',body:'a'.repeat(6000)}).then(r=>r.text());return true})()")
    if not capability(k, ['request', '1'], 'request'):
        return
    good(k, 'eval', "(async()=>{await fetch('/qa-binary').then(r=>r.arrayBuffer());const controller=new AbortController();const request=fetch('/qa-slow',{signal:controller.signal}).catch(()=>true);setTimeout(()=>controller.abort(),30);await request;await new Promise(r=>setTimeout(r,80));return true})()")
    good(k, 'eval', "fetch('http://127.0.0.1:1/qa-unreachable').catch(()=>true)")
    listing = good(k, '--json', 'requests')
    data = json.loads(listing['stdout'])
    entries = data.get('networkEntries', data.get('data', {}).get('networkEntries', []))
    require(entries, 'requests JSON omitted network entries')
    for resource, count in (('/api', 3), ('/net-big', 1), ('/qa-binary', 1)):
        matching = [e for e in entries if e.get('url', '').endswith(resource)]
        require(len(matching) == count and all(e.get('status') == 200 for e in matching), 'successful fetch/XHR duplicated as status 0: ' + str(matching))
    failed = [e for e in entries if e.get('url', '').endswith('/qa-unreachable')]
    require(len(failed) == 1 and failed[0].get('status') == 0, 'genuinely failed fetch hidden or duplicated: ' + str(failed))
    binary = next((e for e in entries if e.get('url', '').endswith('/qa-binary') and 'method' in e), None)
    require(binary is not None and binary.get('bodyUnavailable') is True and not binary.get('body'), 'binary response missing unavailable flag: ' + str(binary))
    aborted_entry = next((e for e in entries if e.get('url', '').endswith('/qa-slow') and 'method' in e), None)
    require(aborted_entry is not None and aborted_entry.get('aborted') is True and aborted_entry.get('status') == 0, 'aborted fetch missing aborted/status flags: ' + str(aborted_entry))
    for kind in ('fetch', 'xhr'):
        entry = next((e for e in entries if e.get('type') == kind and e.get('requestBody') == 'qa-' + kind + '-body'), None)
        if entry is None:
            raise AssertionError(kind + ' request body missing')
        require(entry.get('method') == 'POST' and entry.get('status') == 200, kind + ' method/status missing')
        require(entry.get('requestHeaders', {}).get('x-qa') == kind, kind + ' request header missing')
        require(entry.get('responseHeaders', {}).get('x-probe') == 'hdr', kind + ' response header missing')
        require(entry.get('body') == 'real', kind + ' response body missing')
    require(any(e.get('requestBodyTruncated') and len(e.get('requestBody', '')) == 4096 for e in entries), 'request truncation flag missing')
    require(any(e.get('bodyTruncated') and len(e.get('body', '')) == 4096 for e in entries), 'response truncation flag missing')
    # Public numeric IDs must retrieve the same recorded response, with no guessed index.
    text = good(k, 'requests')['stdout']
    ids = re.findall(r'^\s*(\d+)[ .:)\t]', text, re.MULTILINE)
    require(ids, 'requests did not expose numeric IDs: ' + text)
    details = [good(k, 'request', number)['stdout'] for number in ids]
    require(any('qa-xhr-body' in detail and 'hdr' in detail for detail in details), 'request N omitted XHR detail')
    bodies = [good(k, 'response-body', number)['stdout'] for number in ids]
    require(any('real' in body for body in bodies), 'response-body N omitted bytes')
    good(k, 'goto', U + '/step5')
    secret = 'qa-private-' + secrets.token_hex(12)
    k.env['QA_NETWORK_VALUE'] = secret
    good(k, 'fill', '#i', '--env', 'QA_NETWORK_VALUE')
    good(k, 'eval', "fetch('/api',{method:'POST',body:document.querySelector('#i').value}).then(r=>r.text())")
    # Navigation replaces the trace; use IDs from the current trace for secret redaction.
    good(k, '--json', 'requests')
    current = re.findall(r'^\s*(\d+)[ .:)\t]', good(k, 'requests')['stdout'], re.MULTILINE)
    require(current, 'requests after navigation did not expose numeric IDs')
    redacted_number = None
    for number in current:
        detail = k.go(['--json', 'request', number])
        require(detail['rc'] == 0, 'current trace request lookup failed: ' + str(detail))
        request = json.loads(detail['stdout']).get('request', {})
        if request.get('requestBody') == '[redacted]' and request.get('body') == 'real':
            redacted_number = number
    require(redacted_number is not None, 'secret request was not recorded with body redacted')
    assert redacted_number is not None
    response = good(k, 'response-body', redacted_number)
    require('real' in response['stdout'], 'redacted request response body missing: ' + str(response))
    require(all(secret not in r['stdout'] + r['stderr'] for r in k.log), '--env secret leaked in request diagnostics')
    require(all(secret not in p.read_text() for p in (k.d / 'sessions').rglob('daemon.log')), '--env secret leaked in daemon log')


def https(k):
    cert, key = k.d / 'cert.pem', k.d / 'key.pem'
    subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', str(key), '-out', str(cert), '-days', '1', '-subj', '/CN=localhost'], check=True, capture_output=True)
    server = S(('127.0.0.1', 0), H)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = 'https://localhost:' + str(server.server_port) + '/plain'
    try:
        rejected = k.go(['open', url])
        require(rejected['rc'] != 0, 'self-signed HTTPS silently trusted without opt-in')
        k.stop()
        if capability(k, ['open', url, '--trust-localhost'], 'trust'):
            require(k.value('location.protocol') == 'https:', 'trusted localhost did not load HTTPS')
            require(k.value('document.querySelector("#o").textContent') == 'ok', 'trusted HTTPS body missing')
    finally:
        server.shutdown()
        server.server_close()


def https_foreign_frame(k):
    """Trust accepted for 127.0.0.1 must not leak to another certificate host."""
    cert, key = k.d / 'boundary-cert.pem', k.d / 'boundary-key.pem'
    subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', str(key), '-out', str(cert), '-days', '1', '-subj', '/CN=localhost'], check=True, capture_output=True)
    foreign_hits = []
    foreign_host = '127.0.0.1.nip.io'
    require(socket.gethostbyname(foreign_host) == '127.0.0.1', 'foreign fixture hostname did not resolve to local server')

    class Boundary(H):
        def do_GET(self):
            port = boundary_port
            if (self.headers.get('Host') or '').startswith(foreign_host + ':') and self.path == '/foreign-frame':
                foreign_hits.append(self.path)
            if self.path == '/control':
                return self.send(b'reachable', [('Content-Type', 'text/plain')])
            if self.path == '/boundary':
                page = '<h1>Boundary root</h1><iframe src="https://127.0.0.1:' + str(port) + '/local-frame"></iframe>'
                return self.send(page.encode(), [('Content-Type', 'text/html')])
            if self.path == '/local-frame':
                return self.send(b'<button>LOCAL_FRAME_OK</button>', [('Content-Type', 'text/html')])
            if self.path == '/foreign-frame':
                return self.send(b'<button>FOREIGN_FRAME_SENTINEL</button>', [('Content-Type', 'text/html')])
            return super().do_GET()

    server = S(('127.0.0.1', 0), Boundary)
    boundary_port = server.server_port
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = 'https://127.0.0.1:' + str(server.server_port) + '/boundary'
        if not capability(k, ['open', url, '--trust-localhost'], 'trust'):
            return
        good(k, 'eval', 'new Promise(r=>setTimeout(()=>r(true),200))')
        snapshot = good(k, 'snapshot')['stdout']
        require('LOCAL_FRAME_OK' in snapshot, 'allowed local frame did not load: ' + snapshot)
        foreign_url = 'https://' + foreign_host + ':' + str(boundary_port)
        # A direct fixture-only control proves reachability; the browser must still reject trust.
        probe = subprocess.run(['curl', '--silent', '--insecure', '--noproxy', '*', '--resolve', foreign_host + ':' + str(boundary_port) + ':127.0.0.1', foreign_url + '/control'], capture_output=True, text=True, timeout=5)
        require(probe.returncode == 0 and probe.stdout == 'reachable', 'foreign fixture was unreachable: ' + probe.stderr)
        good(k, 'eval', '(()=>{const f=document.createElement("iframe");f.src=' + json.dumps(foreign_url + '/foreign-frame') + ';document.body.append(f);return true})()')
        good(k, 'eval', 'new Promise(r=>setTimeout(()=>r(true),800))')
        snapshot = good(k, 'snapshot')['stdout']
        require('FOREIGN_FRAME_SENTINEL' not in snapshot, 'foreign TLS frame trusted after localhost exception')
        require(foreign_hits == [], 'foreign HTTPS server received HTTP request: ' + str(foreign_hits))
    finally:
        server.shutdown()
        server.server_close()


CASES = {'keyboard': keyboard, 'held-dialog': held_dialog, 'capture-pdf-media': capture, 'state-roundtrip': state, 'upload-multiple': upload, 'request-details': requests, 'cross-origin-ref-identity': frames, 'https-local-opt-in': https, 'https-trust-does-not-leak-foreign-frame': https_foreign_frame}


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
        directory = tempfile.mkdtemp(prefix='b5-', dir='/tmp')
        k = Driver('bkit', args.binary, directory)
        row = {'scenario': name, 'engine': MODE, 'status': 'PASS', 'note': '', 'load_start': load_gate.full()}
        try:
            callback(k)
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
