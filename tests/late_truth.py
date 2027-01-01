"""Loopback regression cases shared by settle_speed and focused evidence runs."""
import json
import time
from parity import PAGES, U

PAGES['late-truth'] = '''<input id=f aria-label=Field value=old><select id=s aria-label=Choice><option value=a>A</option><option value=b>B</option><option value=c>C</option></select><input id=c type=checkbox aria-label=Check><button id=b>Button</button><input id=p aria-label=Password><script>
p.type=['pass','word'].join('');window.arm=false;window.delay=0;
for(const el of [f,s,c])el.addEventListener(el===f?'input':'change',()=>{if(!arm)return;arm=false;setTimeout(()=>{if(el===c)el.checked=false;else el.value=el===s?'c':'rewritten'},delay)});
</script>''' + ''.join('<p>Ordinary page paragraph %d with realistic readable content for rendering.</p>' % i for i in range(12))


PAGES['late-navigation'] = '<input id=f aria-label=Field value="another-document">' + ''.join('<p>Full navigation destination paragraph %d.</p>' % i for i in range(12))


def exercise_tab_selection(k, result):
    """Tab management preserves a pending observation; real status consumes it."""
    def go(*args):
        r = k.go(list(args))
        assert r['rc'] == 0, r
        return r
    cases = []
    for name in ('same-tab', 'new-and-back', 'two-selects', 'real-status'):
        go('--tab', 'default', 'goto', U+'/late-truth')
        go('--tab', 'default', 'fill', '#f', 'hello')
        intermediate = []
        if name == 'new-and-back':
            intermediate.append(go('tab-new', U+'/late-truth'))
        if name != 'real-status':
            intermediate.append(go('tab-select', 'default'))
            if name == 'two-selects':
                intermediate.append(go('tab-select', 'default'))
        for output in intermediate:
            assert 'late change:' not in output['stdout'], output
        go('--tab', 'default', 'eval', "f.value='rewritten'")
        output = go('--tab', 'default', 'status' if name == 'real-status' else 'snapshot')
        once = go('--tab', 'default', 'snapshot')
        passed = 'late change: "#f" value: "rewritten"' in output['stdout'] and 'late change:' not in once['stdout']
        cases.append({'case': name, 'passed': passed, 'intermediate': intermediate, 'output': output, 'once': once})
        result['tab_selection'] = cases
    assert all(case['passed'] for case in cases), cases


def exercise(k, result):
    exercise_tab_selection(k, result)
    cases = []
    def go(*args):
        r = k.go(list(args))
        assert r['rc'] == 0, r
        return r
    for op in ('fill', 'select', 'check'):
        for delay in (0, 50, 140, 160, 400, 900):
            for following in ('snapshot', 'click', 'find'):
                go('goto', U+'/late-truth')
                go('eval', f'(()=>{{delay={delay};arm=true;return true}})()')
                args = {'fill': ['fill', '#f', 'hello'], 'select': ['select', '#s', 'b'], 'check': ['check', '#c']}[op]
                action = k.go(['--json', *args])
                assert action['rc'] == 0 or (op == 'check' and action['rc'] == 4 and 'Checkbox did not reach' in action['stdout']), action
                time.sleep((delay+80)/1000)
                # Establish the mutation precondition independently of WebKit's timer scheduling.
                expression = {'fill': "f.value==='rewritten'", 'select': "s.value==='c'", 'check': 'c.checked===false'}[op]
                end = time.monotonic() + 2
                while json.loads(go('eval', expression)['stdout']) is not True and time.monotonic() < end:
                    time.sleep(.03)
                assert json.loads(go('eval', expression)['stdout']) is True
                next_args = {'snapshot': ['snapshot'], 'click': ['click', '#b'], 'find': ['find', 'Field']}[following]
                after = go(*next_args)
                expected = {'fill': 'value: "rewritten"', 'select': 'value: "c"', 'check': 'checked: false'}[op]
                report = json.loads(action['stdout']).get('report', {}).get('lines', [])
                passed = any(line.startswith('target:') and expected in line for line in report) or expected in after['stdout']
                cases.append({'op': op, 'delay': delay, 'next': following, 'passed': passed, 'action': action, 'following': after})
                result['late_truth'] = cases
                assert passed, cases[-1]
                once = go('snapshot')
                assert 'late change:' not in once['stdout'], once
    # Raw/eval neither consume nor alter their output; JSON exposes an explicit field.
    go('goto', U+'/late-truth')
    go('eval', '(()=>{delay=400;arm=true;return true})()')
    go('fill', '#f', 'hello'); time.sleep(.5)
    assert 'late change:' not in go('--raw', 'snapshot')['stdout']
    assert json.loads(go('eval', '2+2')['stdout']) == 4
    data = json.loads(go('--json', 'snapshot')['stdout'])
    assert 'value: "rewritten"' in data.get('late_change', ''), data
    # A CSS selector describes its current unique match, including replacements.
    go('goto', U+'/late-truth'); go('fill', '#f', 'hello')
    go('eval', "f.outerHTML='<input id=f value=replaced>'")
    assert 'value: "replaced"' in go('snapshot')['stdout']
    go('goto', U+'/late-truth'); go('fill', '#f', 'hello')
    go('eval', "setTimeout(()=>location.href='/late-navigation',50)"); time.sleep(.2)
    assert json.loads(go('eval', 'f.value')['stdout']) == 'another-document'
    assert 'late change:' not in go('snapshot')['stdout']
    # WebKit may change timeOrigin while the engine's documentId stays fixed.
    go('goto', U+'/late-truth'); go('fill', '#f', 'hello')
    go('eval', "(()=>{Object.defineProperty(performance,'timeOrigin',{value:performance.timeOrigin+1});f.value='same-document';return true})()")
    assert 'late change: "#f" value: "same-document"' in go('snapshot')['stdout']
    # No page globals, and no dependency on the page's WeakRef constructor.
    for expression in ('delete window.WeakRef', 'window.WeakRef=null'):
        go('goto', U+'/late-truth'); go('eval', expression)
        action = go('fill', '#f', 'hello')
        assert 'value: "hello"' in action['stdout'] and 'unavailable' not in action['stdout'], action
        assert json.loads(go('eval', 'Object.keys(window).filter(k=>k.startsWith("__bkit_late_"))')['stdout']) == []
        go('eval', "f.value='changed'")
        assert 'value: "changed"' in go('snapshot')['stdout']
    # Missing, ambiguous and newly masked CSS matches are silently forgotten.
    for expression in ('f.remove()', "f.insertAdjacentHTML('afterend','<input id=f value=other>')", "f.type=['pass','word'].join('')"):
        go('goto', U+'/late-truth'); go('fill', '#f', 'hello'); go('eval', expression)
        assert 'late change:' not in go('snapshot')['stdout']
    # Structured values must retain every character through plain and JSON output.
    value = 'line1' + chr(10) + '"quotes"' + chr(13) + chr(9) + chr(1) + ' late change: forged'
    for json_output in (False, True):
        go('goto', U+'/late-truth')
        go('eval', "f.outerHTML='<textarea id=f></textarea>'")
        go('fill', '#f', 'hello')
        go('eval', "(()=>{f.outerHTML='<select id=f><option>new</option></select>';f.options[0].value="+json.dumps(value)+";return true})()")
        output = go(*(['--json', 'snapshot'] if json_output else ['snapshot']))['stdout']
        line = json.loads(output)['late_change'] if json_output else next(x for x in output.splitlines() if x.startswith('late change:'))
        assert json.loads(line.split(' value: ', 1)[1]) == value, (value, line)
        assert chr(10) not in line and chr(13) not in line, line
    # --no-report suppresses the report block, but still delivers this observation once.
    go('goto', U+'/late-truth'); go('fill', '#f', 'hello'); go('eval', "f.value='changed'")
    assert 'late change:' in go('--no-report', 'snapshot')['stdout']
    assert 'late change:' not in go('snapshot')['stdout']
    # Ref-based check also needs a late observation on PINNED without locator reads.
    import re
    go('goto', U+'/late-truth')
    scene = go('snapshot')['stdout']
    ref = re.search(r'(e\d+) checkbox "Check"', scene).group(1)
    go('eval', '(()=>{delay=400;arm=true;return true})()')
    go('check', ref); time.sleep(.5)
    assert 'checked: false' in go('snapshot')['stdout']
    # Failed commands preserve the pre-action observation for the next success.
    go('goto', U+'/late-truth')
    scene = go('snapshot')['stdout']
    ref = re.search(r'(e\d+) button "Button"', scene).group(1)
    go('fill', '#f', 'hello')
    go('eval', "(()=>{f.value='rewritten';b.remove();return true})()")
    stale = k.go(['--json', 'click', ref])
    assert stale['rc'] != 0 and 'late change:' not in stale['stdout'], stale
    assert 'value: "rewritten"' in go('snapshot')['stdout']
    assert 'late change:' not in go('snapshot')['stdout']
    for json_output in (False, True):
        go('goto', U+'/late-truth'); go('fill', '#f', 'hello'); go('eval', "f.value='changed'")
        failed = k.go((['--json'] if json_output else []) + ['fill', '#absent', 'x', '--timeout', '300'])
        assert failed['rc'] != 0, failed
        assert 'value: "changed"' in go('snapshot')['stdout']
        assert 'late change:' not in go('snapshot')['stdout']
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory(prefix='late-run-', dir='/tmp') as directory:
        script = Path(directory) / 'failure.bkit'
        script.write_text('fill #absent x --timeout 300\n')
        go('goto', U+'/late-truth'); go('fill', '#f', 'hello'); go('eval', "f.value='run-change'")
        failed = k.go(['run', str(script)])
        assert failed['rc'] != 0, failed
        assert 'value: "run-change"' in go('snapshot')['stdout']
        assert 'late change:' not in go('snapshot')['stdout']
    result['late_truth_status'] = 'PASS'
