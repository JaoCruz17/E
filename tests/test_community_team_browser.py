"""Real HTTP/orchestrator + browser with fake completions only. No external model calls."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix='vo-team-browser-') as tmp:
    temp=Path(tmp)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    base=f'http://127.0.0.1:{port}'
    env=dict(os.environ,VO_STATUS_DIR=tmp+'/data',VO_CONFIG=tmp+'/data/config.json',
        VO_OPENCLAW_PATH=tmp+'/openclaw',VO_PORT=str(port),VO_PROVIDER_LAYER='0',
        VO_OPENCODE_ENABLED='true',VO_OPENCODE_BIN=str(ROOT/'tests/tools/fake-opencode'),
        XDG_DATA_HOME=tmp+'/xdg',VO_OPENCODE_CONFIG_DIR=tmp+'/private/config',
        VO_OPENCODE_WORKSPACE_ROOT=tmp+'/agents',VO_OPENCODE_MAIN_WORKSPACE=tmp+'/main',
        VO_CODEX_ENABLED='false',VO_CLAUDE_CODE_ENABLED='false',VO_HERMES_ENABLED='false',
        PYTHONDONTWRITEBYTECODE='1',TEAM_FAKE_LOG=tmp+'/calls.jsonl')
    private=temp/'private/config';private.mkdir(parents=True)
    (private/'opencode.json').write_text(json.dumps({'model':'openrouter/fake/model'}))
    (temp/'private/openrouter.key').write_text('dummy-browser-team-key')
    # Replace the one network boundary, not the manager, routing, storage or queue.
    wrapper=temp/'server-fixture.py'
    wrapper.write_text('''import sys,runpy,json,os,time
sys.path.insert(0,sys.argv[1]+'/app')
import community_team
from pathlib import Path
def complete(key,model,messages,max_tokens):
    payload=json.loads(messages[1]['content'])
    with open(os.environ['TEAM_FAKE_LOG'],'a') as f:
        f.write(json.dumps({'model':model,'messages':messages,'max_tokens':max_tokens})+'\\n')
    time.sleep(1 if 'slow' in payload['task'] else .15)
    if 'fail' in payload['task']:raise community_team.TeamError('Falha simulada do modelo')
    return {'text':'Contribuição com '+str(len(payload['previousContributions']))+' anteriores. <script>window.BAD=true</script>', 'truncated':False,'usage':{'total_tokens':18}}
community_team._complete=complete
runpy.run_path(sys.argv[1]+'/app/server.py',run_name='__main__')
''')
    with tempfile.TemporaryFile() as log:
        proc=subprocess.Popen([sys.executable,str(wrapper),str(ROOT)],cwd=ROOT,env=env,stdout=log,stderr=log)
        try:
            for _ in range(100):
                if proc.poll() is not None:
                    log.seek(0);raise RuntimeError(log.read().decode())
                try:urllib.request.urlopen(base+'/health',timeout=.2);break
                except OSError:time.sleep(.1)
            else:raise RuntimeError('Fixture server did not start')
            with sync_playwright() as pw:
                b=pw.chromium.launch(args=['--no-sandbox']);context=b.new_context(viewport={'width':1440,'height':1000})
                context.route('**/api/community/openrouter/models',lambda r:r.fulfill(json={'ok':True,'models':[]}))
                page=context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                for profile in ('planner','reviewer'):
                    response=page.request.post(base+'/api/community/agents',data={'action':'create','profile':profile,
                        'name':profile.title(),'role':'Teste '+profile,'instructions':'Use o contexto recebido.'})
                    assert response.ok,response.text()
                page.goto(base+'/openrouter-setup.html#team')
                page.wait_for_function("document.getElementById('teamStart').disabled===false")
                assert page.locator('#teamPanel').is_visible()
                assert not (temp/'calls.jsonl').exists()
                page.locator('#teamProfile0').select_option('planner')
                page.locator('#teamProfile1').select_option('reviewer')
                page.locator('#teamTask').fill('Prepare um plano curto.')
                page.locator('#teamConsent').check()
                page.locator('#teamStart').click()
                page.wait_for_function("document.getElementById('teamStatus').textContent.startsWith('Concluída')")
                assert page.locator('#teamFinalSection').is_visible()
                assert '2 anteriores' in page.locator('#teamFinal').inner_text()
                assert page.evaluate('window.BAD===undefined')
                calls=[json.loads(l) for l in (temp/'calls.jsonl').read_text().splitlines()]
                assert len(calls)==3
                assert '1 anteriores' in json.loads(calls[2]['messages'][1]['content'])['previousContributions'][1]['text']
                with page.expect_download() as event:page.locator('#teamExport').click()
                export=temp/'result.json';event.value.save_as(export)
                row=json.loads(export.read_text());assert row['status']=='completed'
                assert 'dummy-browser-team-key' not in export.read_text()
                run_id=row['id']
                # Origin restrictions and request confirmation are enforced server-side too.
                request={'requestId':'b'*32,'task':'Test','profiles':['planner','reviewer'],'confirmCosts':True,'maxTokens':512}
                assert page.request.post(base+'/api/community/team/start',data=request,
                    headers={'Origin':'https://evil.example'}).status==403
                assert page.request.post(base+'/api/community/team/stop',data={'id':run_id},
                    headers={'Origin':'https://evil.example'}).status==403
                token=page.request.get(base+'/api/access/agent-token').json()['token']
                auth={'Authorization':'Bearer '+token}
                assert page.request.get(base+'/api/community/team',headers=auth).status==403
                assert page.request.post(base+'/api/community/team/start',data=request,headers=auth).status==403
                assert page.request.post(base+'/api/community/team/stop',data={'id':run_id},headers=auth).status==403
                assert page.request.post(base+'/api/community/team/start',data={**request,'confirmCosts':False}).status==400
                assert page.request.post(base+'/api/community/team/start',data={**request,'requestId':run_id}).status==200
                assert len((temp/'calls.jsonl').read_text().splitlines())==3
                # Persisted results survive page reload, without replaying calls.
                page.reload();page.wait_for_function("document.getElementById('teamFinalSection').hidden===false")
                assert len((temp/'calls.jsonl').read_text().splitlines())==3
                shots=os.environ.get('VO_TEST_SCREENSHOTS')
                if shots:
                    out=Path(shots);out.mkdir(parents=True,exist_ok=True)
                    for width in (1440,390):
                        page.set_viewport_size({'width':width,'height':1000 if width>700 else 844})
                        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
                        page.screenshot(path=str(out/f'team-{width}.png'),full_page=True)
                    page.set_viewport_size({'width':1440,'height':1000})
                # Cancel while a request is in flight: keep the partial response, skip all later steps.
                page.locator('#teamTask').fill('slow task')
                page.locator('#teamConsent').check();page.locator('#teamStart').click()
                page.wait_for_function("document.getElementById('teamStop').disabled===false")
                page.locator('#teamStop').click()
                page.wait_for_function("document.getElementById('teamStatus').textContent.startsWith('Parada ·')")
                assert len((temp/'calls.jsonl').read_text().splitlines())==4
                # Model errors stop the workflow; no automatic retry or synthesis.
                page.locator('#teamTask').fill('fail task');page.locator('#teamConsent').check();page.locator('#teamStart').click()
                page.wait_for_function("document.getElementById('teamStatus').textContent.startsWith('Falhou')")
                assert len((temp/'calls.jsonl').read_text().splitlines())==5
                # Lost POST response: team runs once, browser blocks duplicate and recovers from server history.
                def lose_response(route):
                    route.fetch();route.abort()
                page.route('**/api/community/team/start',lose_response)
                page.locator('#teamTask').fill('Recuperar conexão');page.locator('#teamConsent').check();page.locator('#teamStart').click()
                page.locator('#teamRecovery').wait_for(state='visible')
                assert page.locator('#teamStart').is_disabled()
                page.unroute('**/api/community/team/start')
                page.locator('#teamRecover').click()
                page.wait_for_function("document.getElementById('teamStatus').textContent.startsWith('Concluída')")
                assert len((temp/'calls.jsonl').read_text().splitlines())==8
                assert not errors,errors
                b.close()
            print('PASS: real team API/manager/storage with fake network; ordered sharing/synthesis, export, consent, origin, idempotency, reload, cancel, failure/no retry, lost-response recovery, mobile.')
        finally:
            proc.terminate()
            try:proc.wait(timeout=5)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()
