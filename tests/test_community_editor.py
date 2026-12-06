"""Isolated browser smoke test. Requires playwright + chromium; no user data is used."""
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

ROOT = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix='vo-atelier-') as data:
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    env = dict(os.environ, VO_STATUS_DIR=data, VO_CONFIG=data+'/config.json', VO_OPENCODE_ENABLED='false', VO_PORT=str(port), VO_PROVIDER_LAYER='0', VO_GATEWAY_URL='',
               VO_CODEX_ENABLED='false', VO_CLAUDE_CODE_ENABLED='false', VO_HERMES_ENABLED='false')
    base = f'http://127.0.0.1:{port}'
    with tempfile.TemporaryFile() as logs:
        proc = subprocess.Popen([sys.executable, 'app/server.py'], cwd=ROOT, env=env, stdout=logs, stderr=logs)
        try:
            for _ in range(100):
                if proc.poll() is not None:
                    logs.seek(0)
                    raise RuntimeError(logs.read().decode())
                try:
                    urllib.request.urlopen(base + '/health', timeout=.2)
                    break
                except OSError:
                    time.sleep(.1)
            else:
                raise RuntimeError('Test server startup failed')
            with sync_playwright() as p:
                browser = p.chromium.launch(args=['--no-sandbox'])
                page = browser.new_page(viewport={'width':1440, 'height':960})
                errors = []
                page.on('pageerror', lambda e: errors.append(str(e)))
                page.goto(base + '/community-editor.html')
                page.wait_for_function("document.getElementById('status').textContent.includes('sincronizado')")
                assert page.locator('.catalog-item').count() == 32
                baseline = page.request.get(base + '/api/office-config').json()
                count = len(baseline['furniture'])
                def world(x,y):
                    r = page.locator('#map').bounding_box()
                    return {'x':r['width']*x/1000, 'y':r['height']*y/740}
                # Addition and deletion with undo/redo.
                page.locator('[data-type="plant"]').click()
                page.locator('#map').click(position=world(500,650))
                assert f'{count+1} peças' in page.locator('#stats').inner_text()
                page.keyboard.press('Escape')
                page.keyboard.press('Delete')
                assert f'{count} peças' in page.locator('#stats').inner_text()
                page.locator('#undo').click()
                assert f'{count+1} peças' in page.locator('#stats').inner_text()
                page.locator('#redo').click()
                assert f'{count} peças' in page.locator('#stats').inner_text()
                page.locator('#undo').click()
                # Add, rotate, duplicate and move a desk.
                page.locator('[data-type="desk"]').click()
                page.locator('#map').click(position=world(480,650))
                page.keyboard.press('Escape')
                page.keyboard.press('r')
                page.locator('#duplicate').click()
                page.locator('#map').focus()
                page.keyboard.press('ArrowRight')
                # Ambient palette and wall addition.
                page.locator('[data-tab="surfaces"]').click()
                page.locator('#palettes button').filter(has_text='Jardim urbano').click()
                page.locator('#wallDraw').click()
                page.locator('#map').click(position=world(400,600))
                page.locator('#map').click(position=world(600,600))
                page.keyboard.press('Escape')
                page.locator('#save').click()
                page.wait_for_function("document.getElementById('status').textContent.includes('Salvo!')")
                result = page.request.get(base + '/api/office-config').json()
                assert len(result['furniture']) == count+3
                assert len(result['walls']['interior']) == len(baseline['walls']['interior'])+1
                assert result['floor']['color1'] == '#c4baa0'
                assert result['agents'] == baseline['agents']
                assert result['branches'] == baseline['branches']
                assert result['pet'] == baseline['pet']
                # Reload proves persistence.
                page.reload()
                page.wait_for_function("document.getElementById('status').textContent.includes('sincronizado')")
                assert f'{count+3} peças' in page.locator('#stats').inner_text()
                # Conflict: second editor must not overwrite first editor.
                other = browser.new_page()
                other.goto(base + '/community-editor.html')
                other.wait_for_function("document.getElementById('status').textContent.includes('sincronizado')")
                other.locator('[data-tab="surfaces"]').click()
                other.locator('#palettes button').filter(has_text='Café & madeira').click()
                other.locator('#save').click()
                other.wait_for_function("document.getElementById('status').textContent.includes('Salvo!')")
                page.locator('[data-tab="surfaces"]').click()
                page.locator('#palettes button').filter(has_text='Estúdio noturno').click()
                page.locator('#save').click()
                page.wait_for_function("document.getElementById('status').textContent.includes('outra janela')")
                # Export/import and malformed input validation.
                with page.expect_download() as download:
                    page.locator('#export').click()
                exported = Path(data)/'export.json'
                download.value.save_as(exported)
                assert len(json.loads(exported.read_text())['furniture']) == count+3
                page.locator('[data-tab="files"]').click()
                page.locator('#file').set_input_files({'name':'bad.json','mimeType':'application/json','buffer':b'{"canvasWidth":1}'})
                page.wait_for_function("document.getElementById('status').textContent.includes('Dimensões')")
                # Nested invalid structures must not be adopted, exported or added to history.
                expected = json.loads(exported.read_text())
                server_before = page.request.get(base + '/api/office-config').json()
                def exported_layout():
                    with page.expect_download() as event:
                        page.locator('#export').click()
                    target = Path(data)/'check-export.json'
                    event.value.save_as(target)
                    return json.loads(target.read_text())
                undo_before = page.locator('#undo').is_disabled()
                redo_before = page.locator('#redo').is_disabled()
                for field, value in [('sections', {}), ('sections', [None]),
                                     ('sections', [{'x':0,'w':'bad'}]),
                                     ('topWall', 'bad'), ('height', 'bad')]:
                    invalid = json.loads(json.dumps(expected))
                    invalid['walls'][field] = value
                    page.locator('#file').set_input_files({'name':'invalid-nested.json',
                        'mimeType':'application/json','buffer':json.dumps(invalid).encode()})
                    page.wait_for_function("document.getElementById('status').classList.contains('error')")
                    assert exported_layout() == expected
                    assert page.locator('#undo').is_disabled() == undo_before
                    assert page.locator('#redo').is_disabled() == redo_before
                # A render exception after validation must also restore the old state.
                candidate = json.loads(json.dumps(expected))
                candidate['canvasWidth'] = 1200
                page.evaluate("""() => {
                    const original = CanvasRenderingContext2D.prototype.clearRect;
                    CanvasRenderingContext2D.prototype.clearRect = function(...args) {
                        CanvasRenderingContext2D.prototype.clearRect = original;
                        throw Error('Falha simulada de renderização');
                    };
                }""")
                page.once('dialog', lambda d:d.accept())
                page.locator('#file').set_input_files({'name':'render-failure.json',
                    'mimeType':'application/json','buffer':json.dumps(candidate).encode()})
                page.wait_for_function("document.getElementById('status').textContent.includes('Falha simulada')")
                assert exported_layout() == expected
                assert page.locator('#undo').is_disabled() == undo_before
                assert page.locator('#redo').is_disabled() == redo_before
                assert page.request.get(base + '/api/office-config').json() == server_before
                page.on('dialog', lambda d:d.accept())
                page.locator('#file').set_input_files(str(exported))
                page.wait_for_function("document.getElementById('status').textContent.includes('não salvas')")
                # Mobile view still exposes all basic actions, with no document overflow.
                mobile = browser.new_page(viewport={'width':390,'height':844},is_mobile=True,has_touch=True)
                mobile.goto(base + '/community-editor.html')
                mobile.wait_for_function("document.getElementById('status').textContent.includes('sincronizado')")
                assert mobile.locator('.mobile-actions').is_visible()
                assert mobile.evaluate('document.documentElement.scrollWidth <= innerWidth')
                assert not errors, errors
                browser.close()
                print('PASS: load, 32-item catalog, add, delete, undo/redo, rotate, duplicate, move, palette, wall, save, preservation, reload, conflict, export, import, malformed JSON, nested import rejection, render rollback, mobile.')
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
