"""Isolated unified hub browser test. No API key or model generation. AGPL-3.0-or-later."""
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
with tempfile.TemporaryDirectory(prefix='vo-hub-test-') as tmp:
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
    base=f'http://127.0.0.1:{port}'
    env=dict(os.environ,VO_STATUS_DIR=tmp+'/data',VO_CONFIG=tmp+'/data/config.json',XDG_DATA_HOME=tmp+'/xdg',VO_PORT=str(port),VO_PROVIDER_LAYER='0',
        VO_OPENCODE_ENABLED='true',VO_OPENCODE_BIN=os.environ.get('VO_TEST_OPENCODE_BIN',str(ROOT/'tests/tools/fake-opencode')),
        VO_OPENCODE_CONFIG_DIR=tmp+'/private/config',VO_OPENCODE_WORKSPACE_ROOT=tmp+'/agents',
        VO_OPENCODE_MAIN_WORKSPACE=tmp+'/main',VO_CODEX_ENABLED='false',
        VO_CLAUDE_CODE_ENABLED='false',VO_HERMES_ENABLED='false')
    with tempfile.TemporaryFile() as log:
        proc=subprocess.Popen([sys.executable,'app/server.py'],cwd=ROOT,env=env,stdout=log,stderr=log)
        try:
            for _ in range(100):
                if proc.poll() is not None:
                    log.seek(0);raise RuntimeError(log.read().decode())
                try:
                    urllib.request.urlopen(base+'/health',timeout=.2);break
                except OSError:time.sleep(.1)
            else:raise RuntimeError('Server did not start')
            with sync_playwright() as p:
                b=p.chromium.launch(args=['--no-sandbox'])
                page=b.new_page(viewport={'width':1280,'height':1000})
                errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                catalog = {'ok':True,'models':[{'id':'example/tool-model','name':'Offline fixture',
                            'inputPerMillion':0,'outputPerMillion':0}]}
                page.route('**/api/community/openrouter/models',lambda r:r.fulfill(json=catalog))
                page.goto(base+'/openrouter-setup.html')
                page.wait_for_function("document.getElementById('agentCount').textContent.includes('detectado')")
                assert page.locator('#agentsPanel').is_visible()
                assert not page.locator('#connectionPanel').is_visible()
                assert 'OpenCode Main' in page.locator('#agentsList').inner_text()
                page.get_by_role('tab',name='⚡ Conexão IA').click()
                assert page.locator('#connectionPanel').is_visible()
                assert page.locator('#apiKey').get_attribute('type')=='password'
                page.get_by_role('tab',name='◉ Agentes').click()
                page.locator('#agentName').fill('Revisor')
                assert page.locator('#agentId').input_value()=='revisor'
                page.locator('#agentRole').fill('Revisar resultados')
                page.locator('#agentInstructions').fill('Responda em português. Aponte problemas com clareza.')
                page.locator('#saveAgent').click()
                page.wait_for_function("document.getElementById('agentFeedback').textContent.includes('Agente criado')")
                page.get_by_role('button',name='Editar Revisor',exact=True).click()
                assert page.locator('#agentId').is_disabled()
                assert page.locator('#agentInstructions').input_value().startswith('Responda')
                page.locator('#agentRole').fill('Revisão crítica')
                page.locator('#saveAgent').click()
                page.wait_for_function("document.getElementById('agentFeedback').textContent.includes('Configuração do agente salva')")
                assert 'Revisão crítica' in page.locator('#agentsList').inner_text()
                # Real server persistence, no browser-only fake list; saved forms are clean.
                saved_dialogs = []
                def unexpected_dialog(dialog):
                    saved_dialogs.append(dialog.type)
                    dialog.dismiss()
                page.on('dialog', unexpected_dialog)
                page.reload()
                page.remove_listener('dialog', unexpected_dialog)
                assert not saved_dialogs, saved_dialogs
                page.get_by_role('button',name='Editar Revisor',exact=True).wait_for()
                assert 'Revisão crítica' in page.locator('#agentsList').inner_text()
                meta=json.loads((Path(tmp)/'agents/revisor/opencode-agent.json').read_text())
                assert meta['role']=='Revisão crítica' and meta['model']==''
                roster=page.request.get(base+'/api/agents').json()['agents']
                assert any(a.get('providerKind')=='opencode' and a.get('providerAgentId')=='revisor' for a in roster)
                # Draft guards cover internal actions and real beforeunload.
                page.locator('#agentName').fill('Rascunho')
                page.locator('#agentRole').fill('Não perder')
                page.once('dialog', lambda d:d.dismiss())
                page.locator('#newAgent').click()
                assert page.locator('#agentName').input_value() == 'Rascunho'
                page.once('dialog', lambda d:d.dismiss())
                page.get_by_role('button',name='Editar Revisor',exact=True).click()
                assert page.locator('#agentName').input_value() == 'Rascunho'
                dialogs = []
                def dismiss_reload(dialog):
                    dialogs.append(dialog.type)
                    dialog.dismiss()
                page.once('dialog', dismiss_reload)
                page.evaluate('window.location.reload()')
                page.wait_for_timeout(150)
                assert dialogs == ['beforeunload'], dialogs
                assert page.locator('#agentName').input_value() == 'Rascunho'
                page.once('dialog', lambda d:d.accept())
                page.locator('#newAgent').click()
                assert page.locator('#agentName').input_value() == ''
                page.get_by_role('button',name='Editar Revisor',exact=True).click()
                page.locator('#agentRole').fill('Edição não salva')
                page.once('dialog', lambda d:d.dismiss())
                page.locator('#cancelEdit').click()
                assert page.locator('#agentRole').input_value() == 'Edição não salva'
                page.once('dialog', lambda d:d.accept())
                page.locator('#cancelEdit').click()
                assert page.locator('#agentName').input_value() == ''
                # A failed save keeps values and still warns before discarding.
                page.route('**/api/community/agents', lambda r:r.fulfill(status=500,
                    json={'ok':False,'message':'Falha simulada ao salvar.'}) if r.request.method=='POST' else r.continue_())
                page.locator('#agentName').fill('Preservar erro')
                page.locator('#agentRole').fill('Rascunho recuperável')
                page.locator('#saveAgent').click()
                page.wait_for_function("document.getElementById('agentFeedback').textContent.includes('Falha simulada')")
                assert page.locator('#agentName').input_value() == 'Preservar erro'
                page.once('dialog', lambda d:d.dismiss())
                page.locator('#newAgent').click()
                assert page.locator('#agentRole').input_value() == 'Rascunho recuperável'
                page.once('dialog', lambda d:d.accept())
                page.locator('#newAgent').click()
                page.unroute('**/api/community/agents')
                # Connection status uses the server state after a successful mocked save.
                state = {'ok':True,'configured':False,'model':''}
                def connection_route(route):
                    if route.request.method == 'POST':
                        state.update(configured=True,model='example/tool-model')
                        route.fulfill(json={**state,'message':'Configuração salva (fixture offline).'})
                    else:
                        route.fulfill(json=state)
                page.route('**/api/community/openrouter', connection_route)
                page.reload()
                page.wait_for_function("document.getElementById('connectionStatus').textContent.includes('pendente')")
                page.get_by_role('tab',name='⚡ Conexão IA').click()
                page.locator('#model').select_option('example/tool-model')
                page.locator('#apiKey').fill('dummy-browser-fixture')
                page.locator('#connect').click()
                page.wait_for_function("document.getElementById('loadState').textContent.includes('salva')")
                assert page.locator('#apiKey').input_value() == ''
                page.get_by_role('tab',name='◉ Agentes').click()
                page.wait_for_function("document.getElementById('connectionStatus').textContent.includes('example/tool-model')")
                # Duplicate ID, traversal and foreign origins must fail.
                body={'action':'create','profile':'revisor','name':'Duplicado','role':'Teste'}
                assert page.request.post(base+'/api/community/agents',data=body).status==409
                body['profile']='../../escape'
                assert page.request.post(base+'/api/community/agents',data=body).status==400
                assert page.request.post(base+'/api/community/agents',data=body,headers={'Origin':'https://evil.example'}).status==403
                body.update(action='update',profile='main')
                assert page.request.post(base+'/api/community/agents',data=body).status==400
                # Both dock layouts point to the same hub; no floating duplicate links.
                for width in [1440,390]:
                    other=b.new_page(viewport={'width':width,'height':900},is_mobile=width<640,has_touch=width<640)
                    other.route('**/api/community/openrouter/models',lambda r:r.fulfill(json=catalog))
                    other.goto(base+'/',wait_until='domcontentloaded');other.wait_for_selector('body.vo-ready')
                    bar='.vo-actionbar' if width<640 else '.vo-dock-primary'
                    link=other.locator(bar).get_by_role('link',name='Agentes e IA',exact=True)
                    assert link.is_visible()
                    link.click();other.wait_for_url('**/openrouter-setup.html')
                    other.wait_for_function("document.getElementById('agentCount').textContent.includes('detectado')")
                    assert other.locator('#agentsPanel').is_visible()
                    assert other.evaluate('document.documentElement.scrollWidth<=innerWidth')
                    other.close()
                assert not errors,errors
                b.close()
            print('PASS: tabs, shared hub, create, edit, persistence, roster discovery, duplicate rejection, ID validation, CSRF, protected Main, draft guards, connection status synchronization (mock), mobile.')
        finally:
            proc.terminate()
            try:proc.wait(timeout=5)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()
