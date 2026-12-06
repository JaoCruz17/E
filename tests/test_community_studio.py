"""Independent studio/editor/hub regression checks. No real keys or model requests."""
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
with tempfile.TemporaryDirectory(prefix='vo-studio-test-') as tmp:
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    base=f'http://127.0.0.1:{port}'
    env=dict(os.environ,VO_STATUS_DIR=tmp+'/data',VO_CONFIG=tmp+'/data/config.json',
        VO_PORT=str(port),VO_PROVIDER_LAYER='0',VO_OPENCODE_ENABLED='true',
        VO_OPENCODE_BIN=str(ROOT/'tests/tools/fake-opencode'),XDG_DATA_HOME=tmp+'/xdg',
        VO_OPENCODE_CONFIG_DIR=tmp+'/private/config',VO_OPENCODE_WORKSPACE_ROOT=tmp+'/agents',
        VO_OPENCODE_MAIN_WORKSPACE=tmp+'/main',VO_CODEX_ENABLED='false',
        VO_CLAUDE_CODE_ENABLED='false',VO_HERMES_ENABLED='false',PYTHONDONTWRITEBYTECODE='1')
    with tempfile.TemporaryFile() as log:
        proc=subprocess.Popen([sys.executable,'app/server.py'],cwd=ROOT,env=env,stdout=log,stderr=log)
        try:
            for _ in range(100):
                if proc.poll() is not None:
                    log.seek(0);raise RuntimeError(log.read().decode())
                try:urllib.request.urlopen(base+'/health',timeout=.2);break
                except OSError:time.sleep(.1)
            else:raise RuntimeError('Server did not start')
            with sync_playwright() as pw:
                browser=pw.chromium.launch(args=['--no-sandbox'])
                context=browser.new_context(viewport={'width':1440,'height':1000})
                context.route('**/api/community/openrouter/models',lambda r:r.fulfill(json={'ok':True,'models':[]}))
                page=context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                page.goto(base+'/community-studio.html')
                page.wait_for_function("document.getElementById('studioStatus').textContent.includes('carregada')")
                page.locator('#agentProfile option[value="main"]').wait_for(state='attached')
                original=page.request.get(base+'/api/office-config').json()
                page.locator('#characterName').fill('Aurora')
                page.locator('#hairStyle').select_option('curly')
                page.locator('#glasses').check()
                page.locator('#agentProfile').select_option('main')
                page.locator('#saveCharacter').click()
                page.wait_for_function("document.querySelectorAll('.character-card').length===1")
                saved=page.request.get(base+'/api/office-config').json()
                char=saved['communityCharacters']['characters'][0]
                assert char['name']=='Aurora' and char['profile']=='main'
                assert char['appearance']['hairStyle']=='curly' and char['appearance']['glasses'] is True
                for key in ('furniture','walls','floor','agents','branches','pet'):
                    assert saved.get(key)==original.get(key),key
                # PNG is a real rendered export; library JSON includes no settings/key.
                with page.expect_download() as event:page.locator('#exportPng').click()
                png=Path(tmp)/'portrait.png';event.value.save_as(png)
                assert png.read_bytes().startswith(b'\x89PNG\r\n\x1a\n')
                with page.expect_download() as event:page.locator('#exportCharacters').click()
                exported=Path(tmp)/'characters.json';event.value.save_as(exported)
                assert set(json.loads(exported.read_text()))=={'version','characters'}
                page.reload()
                page.locator('.character-card').get_by_role('button',name='Editar',exact=True).click()
                assert page.locator('#characterName').input_value()=='Aurora'
                assert page.locator('#glasses').is_checked()
                # Bad imports must leave library and server intact.
                bad={'version':1,'characters':[dict(char,appearance={'skinTone':'javascript:bad'})]}
                page.locator('#charactersFile').set_input_files({'name':'bad.json','mimeType':'application/json','buffer':json.dumps(bad).encode()})
                page.wait_for_function("document.getElementById('studioStatus').textContent.includes('Cor inválida')")
                assert page.request.get(base+'/api/office-config').json()==saved
                # Apply only to an agent returned by the normal (limited) office roster.
                page.wait_for_function("document.getElementById('officeAgent').options.length>1")
                agent_key=page.locator('#officeAgent option').nth(1).get_attribute('value')
                page.locator('#officeAgent').select_option(agent_key)
                page.once('dialog',lambda d:d.accept());page.locator('#applyAppearance').click()
                page.wait_for_function("document.getElementById('studioStatus').textContent.includes('Aparência aplicada')")
                applied=page.request.get(base+'/api/office-config').json()
                target=next(a for a in applied['agents'] if a['id']==agent_key or a.get('statusKey')==agent_key)
                assert target['appearance']['hairStyle']=='curly'
                assert target['appearance']['glasses']=='round'
                assert applied['communityCharacters']==saved['communityCharacters']
                # Valid imports and deletion affect only the independent library.
                second=dict(char,id='c_second-character',name='Segundo',profile='')
                incoming={'version':1,'characters':[char,second]}
                page.once('dialog',lambda d:d.accept())
                page.locator('#charactersFile').set_input_files({'name':'valid.json','mimeType':'application/json','buffer':json.dumps(incoming).encode()})
                page.wait_for_function("document.querySelectorAll('.character-card').length===2")
                page.once('dialog',lambda d:d.accept())
                page.locator('.character-card').filter(has_text='Segundo').get_by_role('button',name='Excluir',exact=True).click()
                page.wait_for_function("document.querySelectorAll('.character-card').length===1")
                assert page.request.get(base+'/api/office-config').json()['agents']==applied['agents']
                # A stale studio cannot overwrite a newer layout.
                other=context.new_page();other.goto(base+'/community-studio.html')
                other.wait_for_function("document.getElementById('studioStatus').textContent.includes('carregada')")
                current=page.request.get(base+'/api/office-config');remote=current.json();remote['canvasWidth']=1240
                assert page.request.post(base+'/api/office-config',data=remote,headers={'X-VO-Base-Rev':current.headers['x-vo-rev']}).ok
                other.locator('#characterName').fill('Conflito')
                other.locator('#saveCharacter').click()
                other.wait_for_function("document.getElementById('studioStatus').textContent.includes('Outra janela')")
                assert other.locator('#characterName').input_value()=='Conflito'
                with other.expect_download() as event:other.locator('#exportDraft').click()
                draft_file=Path(tmp)/'draft.json';event.value.save_as(draft_file)
                assert json.loads(draft_file.read_text())['characters'][0]['name']=='Conflito'

                assert page.request.get(base+'/api/office-config').json()['canvasWidth']==1240
                other.once('dialog',lambda d:d.accept());other.close()
                # Hub uses its own portraits and offers templates/search/duplicate drafts.
                hub=context.new_page();hub.goto(base+'/openrouter-setup.html')
                hub.wait_for_function("document.getElementById('agentCount').textContent.includes('detectado')")
                hub.locator('.agent-portrait').wait_for()
                hub.locator('#agentSearch').fill('does-not-exist')
                assert 'Nenhum agente corresponde' in hub.locator('#agentsList').inner_text()
                hub.locator('#agentSearch').fill('')
                hub.locator('#agentTemplates').get_by_role('button',name='Revisor',exact=True).click()
                assert hub.locator('#agentId').input_value()=='revisor'
                hub.locator('#saveAgent').click()
                hub.wait_for_function("document.getElementById('agentFeedback').textContent.includes('Agente criado')")
                hub.get_by_role('button',name='Duplicar Revisor',exact=True).click()
                assert hub.locator('#agentId').input_value()=='revisor-copia'
                with hub.expect_download() as event:hub.locator('#exportAgent').click()
                agent_file=Path(tmp)/'agent.json';event.value.save_as(agent_file)
                hub.once('dialog',lambda d:d.accept());hub.locator('#newAgent').click()
                hub.locator('#agentFile').set_input_files(str(agent_file))
                hub.wait_for_function("document.getElementById('agentFeedback').textContent.includes('Importado')")
                assert hub.locator('#agentId').input_value()=='revisor-copia'
                # No automatic create on import/duplicate.
                assert not any(a['profile']=='revisor-copia' for a in hub.request.get(base+'/api/community/agents').json()['agents'])
                hub.locator('#agentsTab').focus();hub.keyboard.press('ArrowRight')
                assert hub.locator('#connectionPanel').is_visible()
                hub.keyboard.press('Home');assert hub.locator('#agentsPanel').is_visible()
                # Editor additions can be used without pointer selection.
                editor=context.new_page();editor.goto(base+'/community-editor.html')
                editor.wait_for_function("document.getElementById('status').textContent.includes('sincronizado')")
                count=len(remote['furniture'])
                editor.locator('[data-type="plant"]').focus();editor.keyboard.press('Enter')
                editor.locator('#map').focus();editor.keyboard.press('Enter')
                assert f'{count+1} peças' in editor.locator('#stats').inner_text()
                options=editor.locator('#objectPicker option').evaluate_all('(es)=>es.map(e=>e.value)')
                editor.locator('#objectPicker').select_option(next(v for v in options if v.startswith('item:')))
                editor.keyboard.press('ArrowRight');editor.keyboard.press('r')
                editor.locator('[data-tab="surfaces"]').click()
                editor.locator('#roomWidth').fill('1400');editor.locator('#resizeRoom').click()
                editor.locator('#addFloorZone').click();editor.locator('#addWallCoordinates').click()
                editor.locator('#save').click();editor.wait_for_function("document.getElementById('status').textContent.includes('Salvo!')")
                final=page.request.get(base+'/api/office-config').json()
                assert final['canvasWidth']==1400
                assert len(final['floor']['zones'])==len(remote['floor'].get('zones',[]))+1
                assert len(final['walls']['interior'])==len(remote['walls']['interior'])+1
                assert final['communityCharacters']==saved['communityCharacters']
                # Studio responsive render and heading visibility in the hub.
                for route in ('/community-studio.html','/openrouter-setup.html'):
                    mobile=context.new_page();mobile.set_viewport_size({'width':390,'height':844})
                    mobile.goto(base+route);mobile.locator('h1').wait_for(state='visible')
                    assert mobile.evaluate('document.documentElement.scrollWidth<=innerWidth')
                    mobile.close()
                screenshots=os.environ.get('VO_TEST_SCREENSHOTS')
                if screenshots:
                    out=Path(screenshots);out.mkdir(parents=True,exist_ok=True)
                    for width in (1440,390):
                        for slug,route,ready in (
                            ('studio','/community-studio.html?profile=main',"document.getElementById('characterName').value==='Aurora'"),
                            ('agents','/openrouter-setup.html',"document.querySelectorAll('.agent-portrait').length===1"),
                            ('editor','/community-editor.html',"document.getElementById('status').textContent.includes('sincronizado')")):
                            shot=context.new_page();shot.set_viewport_size({'width':width,'height':960 if width>700 else 844})
                            shot.on('pageerror',lambda e:errors.append(str(e)))
                            shot.goto(base+route);shot.wait_for_function(ready)
                            assert shot.evaluate('document.documentElement.scrollWidth<=innerWidth'),(width,slug)
                            shot.screenshot(path=str(out/f'{slug}-{width}.png'),full_page=True);shot.close()
                assert not errors,errors
                browser.close()
            print('PASS: original portraits, save/reload, PNG/JSON, invalid import, appearance assignment, revision conflict, hub portrait/templates/search/duplicate/import, keyboard editor/resize/zones/walls, mobile.')
        finally:
            proc.terminate()
            try:proc.wait(timeout=5)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()
