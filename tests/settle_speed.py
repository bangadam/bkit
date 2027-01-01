#!/usr/bin/env python3
"""Verified effects use a quiet window; delayed page changes remain observable."""
import argparse
import json
import pathlib
import statistics
import tempfile
import time

import load_gate
from late_truth import exercise
from parity import Driver, PAGES, U

PAGES['settle-speed'] = '''<input id=f aria-label=Field><select id=s aria-label=Choice><option value=a>A</option><option value=b>B</option></select><input id=c type=checkbox aria-label=Check><input id=p aria-label=Password><p id=o>initial</p><script>
document.getElementById('p').type=['pass','word'].join('');window.delay=0;window.seq=0;
window.formState=()=>[f.value,s.value,c.checked].join('|');window.previous=formState();setInterval(()=>{const state=formState();if(state===window.previous)return;window.previous=state;if(window.quiet)return;const text=(window.marker||'reaction')+'-'+(++window.seq);setTimeout(()=>o.textContent=text,window.delay)},10);
</script>'''


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--binary', required=True)
    p.add_argument('--output', type=pathlib.Path, required=True)
    p.add_argument('--baseline', action='store_true')
    p.add_argument('--runs', type=int, default=15)
    a = p.parse_args()
    a.output.mkdir(parents=True, exist_ok=True)
    k = Driver('bkit', str(pathlib.Path(a.binary).resolve()), tempfile.mkdtemp(prefix='ss-', dir='/tmp'))
    k.env.pop('BKIT_SESSION', None)
    result = {'load_start': load_gate.full(), 'samples': {}}
    def go(*args):
        r = k.go(list(args))
        assert r['rc'] == 0, r
        return r
    try:
        go('open', U+'/settle-speed')
        for op in ('fill', 'check', 'noop-check', 'select', 'resize'):
            samples = []
            for n in range(a.runs):
                go('eval', '(()=>{window.quiet=true;window.delay=0;window.seq=0;o.textContent="initial";return true})()')
                if op == 'fill':
                    r = go('--json', 'fill', '#f', str(n))
                    assert k.value('f.value') == str(n)
                elif op == 'check' or op == 'noop-check':
                    if op == 'check':
                        go('--no-report', 'uncheck', '#c')
                    r = go('--json', 'check', '#c')
                    assert k.value('c.checked') is True
                elif op == 'select':
                    r = go('--json', 'select', '#s', 'b' if n%2 else 'a')
                    assert k.value('s.value') == ('b' if n%2 else 'a')
                else:
                    r = go('--json', 'resize', str(800+n), '600')
                    assert k.value('innerWidth') == 800+n
                if not a.baseline and n > 0 and op in ('fill', 'select', 'resize', 'noop-check'):
                    window = 0 if op == 'noop-check' else 150
                    assert f'no change within {window} ms' in r['stdout'], r
                samples.append(r['seconds']*1000)
            result['samples'][op] = {'median_ms': statistics.median(samples), 'min_ms': min(samples), 'max_ms': max(samples), 'samples_ms': samples}
            if not a.baseline and op in ('fill', 'select', 'resize', 'noop-check'):
                limit = 350 if op == 'noop-check' else 450
                assert statistics.median(samples) < limit, (op, result['samples'][op])
        for op in ('fill', 'select', 'check'):
            for delay in (0, 100, 300):
                go('eval', '(window.quiet=true)')
                go('--no-report', 'uncheck', '#c')
                go('eval', f'(()=>{{window.quiet=false;window.delay={delay};window.marker="{op}-{delay}";window.seq=0;window.previous=formState();o.textContent="initial";return true}})()')
                args = {'fill': ['fill', '#f', f'value-{delay}'], 'select': ['select', '#s', 'b' if k.value('s.value') == 'a' else 'a'], 'check': ['check', '#c']}[op]
                r = go('--json', *args)
                if delay <= 100:
                    assert f'{op}-{delay}-' in r['stdout'], r
                else:
                    time.sleep(.35)
                    following = go('--json', 'resize', '900', '600')
                    assert f'{op}-{delay}-' in r['stdout'] + following['stdout'], (r, following)
        go('eval', '(window.quiet=true)')
        go('--no-report', 'check', '#c')
        r = go('--json', 'check', '#c')
        if not a.baseline:
            assert 'no change within 0 ms' in r['stdout'], r
        go('--json', 'uncheck', '#c')
        r = go('--json', 'uncheck', '#c')
        if not a.baseline:
            assert 'no change within 0 ms' in r['stdout'], r
        go('--no-report', 'fill', '#p', 'fixture-only')
        go('--json', 'check', '#c')
        for args in (['fill', '#p', 'fixture-only'], ['fill', '#f', 'submitted', '--submit']):
            r = go('--json', *args)
            assert r['seconds'] >= .45, r
            assert '500 ms' in r['stdout'], r
        k.env['BKIT_SPEED_FIXTURE'] = 'dummy-env-fixture'
        r = go('--json', 'fill', '#f', '--env', 'BKIT_SPEED_FIXTURE')
        assert r['seconds'] >= .45 and '500 ms' in r['stdout'], r
        assert 'dummy-env-fixture' not in r['stdout'] + r['stderr'], r
        if not a.baseline:
            exercise(k, result)
        result['status'] = 'PASS'
    except Exception as exc:
        result['status'] = 'FAIL'
        result['error'] = str(exc)
        raise
    finally:
        k.stop()
        result['load_end'] = load_gate.full()
        result['commands'] = k.log
        (a.output/'results.json').write_text(json.dumps(result, indent=2))
        print(json.dumps({key: value for key, value in result.items() if key != 'commands'}, indent=2))

if __name__ == '__main__':
    main()
