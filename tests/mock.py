#!/usr/bin/env python3
"""ADR-0016: observable fetch/XHR mocks, trace labels, runner labels, exclusions."""
import json
from concurrent.futures import ThreadPoolExecutor

from engine_mode import MODE
from evidence import refused, run_cases
from parallel import good, require
from parity import OTHER, PAGES, U

PAGES['mock-page'] = '<button id=b onclick="fetch(\'/api\',{method:\'POST\'}).then(r=>r.text()).then(t=>o.textContent=t)">Fetch</button><div id=o>ready</div>'
PAGES['mock-frame'] = '<iframe src="' + OTHER + '/mock-inner"></iframe><div id=o>waiting</div><script>onmessage=e=>{if(typeof e.data===\'string\')o.textContent=e.data}</script>'
PAGES['mock-inner'] = '<button onclick="fetch(\'/api\',{method:\'POST\'}).then(r=>r.text()).then(t=>parent.postMessage(\'FETCH:\'+t,\'*\'))">Frame fetch</button><button onclick="const x=new XMLHttpRequest();x.open(\'POST\',\'/api\');x.onload=()=>parent.postMessage(\'XHR:\'+x.responseText,\'*\');x.send()">Frame XHR</button>'


def fetched(k, xhr=False):
    expression = "new Promise(resolve=>{let x=new XMLHttpRequest();x.open('POST','/api');x.onload=()=>resolve([x.status,x.responseText]);x.onerror=()=>resolve('ABORT');x.onabort=()=>resolve('ABORT');x.send()})" if xhr else "fetch('/api',{method:'POST'}).then(async r=>[r.status,await r.text()]).catch(()=>'ABORT')"
    return k.value(expression)


def fetch_xhr_routes(k):
    good(k, 'open', U + '/mock-page')
    if MODE == 'PINNED':
        refused(k, 'route', '**/api', '--body', 'MOCK')
        refused(k, 'route-list')
        refused(k, 'unroute')
        return
    good(k, 'route', '**/api', '--body', 'MOCK', '--status', '201')
    require(fetched(k) == [201, 'MOCK'] and fetched(k, True) == [201, 'MOCK'], 'fetch/XHR mock body/status incorrect')
    body = k.d / 'body.txt'
    body.write_text('FROM FILE')
    good(k, 'route', '**/api', '--body-file', str(body), '--status', '202')
    require(fetched(k) == [202, 'FROM FILE'] and fetched(k, True) == [202, 'FROM FILE'], 'body-file mock was not applied')
    listing = json.loads(good(k, '--json', 'route-list')['stdout'])
    require(len(listing['routes']) == 1, 'route replacement unexpectedly duplicated pattern')
    text = good(k, 'requests')['stdout']
    require('[mock]' in text, 'mocked requests not labelled')
    good(k, 'route', '**/api', '--abort')
    require(fetched(k) == 'ABORT' and fetched(k, True) == 'ABORT', 'fetch/XHR abort was ignored')
    good(k, 'unroute', '**/api')
    require(fetched(k) == [200, 'real'], 'unroute did not restore real network')
    require(json.loads(good(k, '--json', 'route-list')['stdout'])['routes'] == [], 'unroute left active pattern')


def exclusions(k):
    good(k, 'open', U + '/mock-page')
    if MODE == 'PINNED':
        refused(k, 'video-start', k.d / 'blocked.mp4')
        return
    good(k, 'route', '**/api', '--body', 'MOCK')
    result = k.go(['--json', 'video-start', str(k.d / 'blocked.mp4')])
    require(result['rc'] == 4 and json.loads(result['stdout']).get('code') == 'mock_active', 'recording with mock route was permitted')
    require(not (k.d / 'blocked.mp4').exists() and not (k.d / 'blocked.mp4.timeline.jsonl').exists(), 'refused recording wrote video/timeline')
    good(k, 'unroute')
    good(k, 'video-start', str(k.d / 'real.mp4'))
    result = k.go(['--json', 'route', '**/api', '--abort'])
    require(result['rc'] == 4, 'route accepted while recording')
    require(json.loads(good(k, '--json', 'route-list')['stdout'])['routes'] == [], 'refused route became active')
    good(k, 'video-stop')
    for resource in ('image', 'script', 'stylesheet', 'document'):
        result = k.go(['route', '**/*', '--resource-type', resource, '--abort'])
        require(result['rc'] == 2, 'unsupported resource silently ignored: ' + resource)


def labels_trace_runner(k):
    good(k, 'open', U + '/mock-page')
    if MODE == 'PINNED':
        refused(k, 'route', '**/api', '--abort')
        return
    trace = k.d / 'mock-trace'
    good(k, 'trace-start', str(trace))
    good(k, 'route', '**/api', '--body', 'MOCK')
    good(k, 'click', '#b')
    good(k, 'expect', 'text', 'MOCK')
    good(k, 'trace-stop')
    timeline = [json.loads(line) for line in (trace / 'timeline.jsonl').read_text().splitlines()]
    require(any(row.get('label') == '[mock]' for row in timeline), 'trace timeline omitted mock label')
    require('[mock]' in (trace / 'requests.json').read_text() or '"mocked":true' in (trace / 'requests.json').read_text().replace(' ', ''), 'trace requests omitted mock provenance')
    good(k, 'unroute')
    script = k.d / 'mock.bkit'
    script.write_text('case "mock provenance"\nopen ' + U + '/mock-page\nroute **/api --body MOCK\nclick #b\nexpect text MOCK\nunroute\nexpect text MOCK\n')
    report = k.d / 'report'
    result = good(k, 'test', str(script), '--workers', '1', '--report', str(report))
    require('[mock]' in result['stdout'], 'runner terminal hid mock provenance')
    cases = json.loads((report / 'results.json').read_text())['cases']
    require(cases[0].get('mocked') is True and '[mock]' in (report / 'junit.xml').read_text(), 'runner JSON/JUnit hid mock provenance')


def session_exclusion(k):
    good(k, 'open', U + '/mock-page')
    if MODE == 'PINNED':
        refused(k, 'route', '**/api', '--abort')
        return
    good(k, 'tab-new', U + '/mock-page')
    good(k, '--tab', 'default', 'route', '**/api', '--abort')
    result = k.go(['--tab', 't1', '--json', 'video-start', str(k.d / 'cross-tab-blocked.mp4')])
    require(result['rc'] == 4, 'route in another tab did not block video')
    good(k, '--tab', 'default', 'unroute')
    for attempt in range(8):
        path = k.d / ('race-' + str(attempt) + '.mp4')
        with ThreadPoolExecutor(2) as pool:
            route = pool.submit(k.go, ['--tab', 'default', '--json', 'route', '**/api', '--abort'])
            video = pool.submit(k.go, ['--tab', 't1', '--json', 'video-start', str(path)])
            routed, recorded = route.result(), video.result()
        require(sum(row['rc'] == 0 for row in (routed, recorded)) == 1, 'route/video race admitted both or rejected both: ' + str([routed, recorded]))
        if routed['rc'] == 0:
            good(k, '--tab', 'default', 'unroute')
            require(not path.exists() and not (k.d / (path.name + '.timeline.jsonl')).exists(), 'losing video reservation wrote an output')
        else:
            good(k, '--tab', 't1', 'eval', 'new Promise(r=>setTimeout(()=>r(true),150))')
            good(k, '--tab', 't1', 'video-stop')


def document_provenance(k):
    good(k, 'open', U + '/mock-page')
    if MODE == 'PINNED':
        refused(k, 'route', '**/api', '--body', 'MOCK')
        return
    good(k, 'route', '**/api', '--body', 'MOCK')
    require(fetched(k) == [200, 'MOCK'], 'fixture did not consume mocked response')
    good(k, 'unroute')
    mocked = k.d / 'mocked-document.mp4'
    good(k, 'video-start', str(mocked))
    good(k, 'eval', 'new Promise(r=>setTimeout(()=>r(true),200))')
    good(k, 'video-stop')
    rows = [json.loads(line) for line in (k.d / 'mocked-document.mp4.timeline.jsonl').read_text().splitlines()]
    require(rows and any(row.get('label') == '[mock]' for row in rows), 'unroute erased mock document provenance from later video')
    good(k, 'reload')
    clean = k.d / 'clean-document.mp4'
    good(k, 'video-start', str(clean))
    good(k, 'eval', 'new Promise(r=>setTimeout(()=>r(true),200))')
    good(k, 'video-stop')
    rows = [json.loads(line) for line in (k.d / 'clean-document.mp4.timeline.jsonl').read_text().splitlines()]
    require(rows and all(row.get('label') != '[mock]' for row in rows), 'fresh unmocked document retained stale mock provenance')


def run_provenance(k):
    good(k, 'open', U + '/mock-page')
    if MODE == 'PINNED':
        refused(k, 'route', '**/api', '--abort')
        return
    script = k.d / 'sticky-run.bkit'
    script.write_text('open ' + U + '/mock-page\nroute **/api --body MOCK\nunroute\nstatus\n')
    result = good(k, 'run', str(script))
    require('[mock]' in result['stdout'], 'run final output lost mock label after unroute')


def cross_origin_routes(k):
    good(k, 'open', U + '/mock-frame')
    if MODE == 'PINNED':
        refused(k, 'route', '**/api', '--body', 'FRAME_MOCK')
        return
    good(k, 'route', '**/api', '--body', 'FRAME_MOCK')
    for button, expected in (('Frame fetch', 'FETCH:FRAME_MOCK'), ('Frame XHR', 'XHR:FRAME_MOCK')):
        good(k, 'click', 'role=button[name="' + button + '"]')
        good(k, 'wait', 'text', expected, '--timeout', '1500')
        require(k.value('document.querySelector("#o").textContent') == expected, 'cross-origin frame route did not apply')
    require('[mock]' in good(k, 'requests')['stdout'], 'frame mock omitted request provenance')
    good(k, 'unroute')
    good(k, 'click', 'role=button[name="Frame fetch"]')
    good(k, 'wait', 'text', 'FETCH:real', '--timeout', '1500')
    require(k.value('document.querySelector("#o").textContent') == 'FETCH:real', 'frame unroute did not restore network')


CASES = {'cross-origin-fetch-xhr-routes': cross_origin_routes, 'run-mock-provenance-survives-unroute': run_provenance, 'fetch-xhr-body-file-abort-unroute': fetch_xhr_routes, 'video-exclusion-and-resource-refusal': exclusions, 'trace-and-runner-mock-provenance': labels_trace_runner, 'session-wide-and-concurrent-exclusion': session_exclusion, 'document-mock-provenance-survives-unroute': document_provenance}


if __name__ == '__main__':
    raise SystemExit(run_cases(CASES, __doc__))
