"""Office HTTP/browser regression with isolated state, public-data fixtures, no paid calls."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix='vo-polyweather-test-') as tmp:
    temp=Path(tmp)
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    base=f'http://127.0.0.1:{port}'
    env=dict(os.environ,VO_STATUS_DIR=tmp+'/data',VO_CONFIG=tmp+'/data/config.json',VO_OPENCLAW_PATH=tmp+'/openclaw',
        VO_PORT=str(port),VO_PROVIDER_LAYER='0',VO_OPENCODE_ENABLED='false',VO_CODEX_ENABLED='false',
        VO_CLAUDE_CODE_ENABLED='false',VO_HERMES_ENABLED='false',XDG_DATA_HOME=tmp+'/xdg',PYTHONDONTWRITEBYTECODE='1',
        POLYWEATHER_TEST_BOOK=tmp+'/book.json')
    (temp/'book.json').write_text(json.dumps({'bid':'.35','ask':'.4'}))
    wrapper=temp/'fixture.py'
    wrapper.write_text('''import json,os,runpy,sys,threading,time
from pathlib import Path
from datetime import datetime,timezone
sys.path.insert(0,sys.argv[1]+'/app');sys.path.insert(0,sys.argv[1]+'/tests')
import community_polyweather
from polyweather import markets
from polyweather.server import Desk
from test_community_polyweather import gamma,book
from urllib.parse import parse_qs,urlsplit
def remote(base,path):
    if base==markets.GAMMA:
        settings=json.loads(Path(os.environ['POLYWEATHER_TEST_BOOK']).read_text())
        if path.startswith('/public-search'):
            events=gamma();city=parse_qs(urlsplit(path).query)['q'][0].removeprefix('highest temperature in ');events[0]['slug']='highest-temperature-in-'+city.lower()+'-on-november-30-2026';events[0]['title']='Highest temperature in '+city+' on November 30?';return {'events':events,'pagination':{'hasMore':False}}
        if path.startswith('/markets/'):
            m=gamma()[0]['markets'][0]
            if settings.get('resolved'):m.update(closed=True,acceptingOrders=False,resolutionStatus='resolved',outcomePrices='["0","1"]')
            return m
        data=gamma();data[0]['slug']=parse_qs(urlsplit(path).query)['slug'][0];return data
    settings=json.loads(Path(os.environ['POLYWEATHER_TEST_BOOK']).read_text())
    token=parse_qs(urlsplit(path).query)['token_id'][0]
    return book(token,settings['bid'],settings['ask'])
markets.public_json=remote
desk=Desk(Path(os.environ['VO_STATUS_DIR'])/'polyweather',autostart=False)
at=datetime.now(timezone.utc).isoformat()
cities=[{'name':'miami','display_name':'Miami','icao':'TEST','temp_unit':'fahrenheit'},{'name':'london','display_name':'London','icao':'TEST','temp_unit':'celsius'}]
rows=[{'city':c['name'],'city_display_name':c['display_name'],'local_date':'2026-11-30','forecast_source_local_date':'2026-11-30','temp_symbol':'°F' if c['name']=='miami' else '°C','current_temp':80 if c['name']=='miami' else 8,'deb_prediction':85 if c['name']=='miami' else 9,'distribution_full':[{'label':'85°F' if c['name']=='miami' else '9°C','probability':.6}]} for c in cities]
desk.feed.data={'health':{'status':'fixture'},'cities':cities,'scan':{'rows':rows,'generated_at':at,'status':'ready','stale':False},'errors':{},'received':{'scan':at}}
def city(name):
    return {'name':name,'temp_symbol':'°F' if name=='miami' else '°C','local_date':'2026-11-30','current':{'temp':80 if name=='miami' else 8,'max_so_far':85 if name=='miami' else 9,'observed_at':at,'settlement_source_label':'TEST FIXTURE','freshness':{'freshness_status':'test'}}}
desk.feed.city=city
community_polyweather._DESKS[str(Path(os.environ['VO_STATUS_DIR']).resolve())]=desk
def marks():
    while True:
        try:desk.sync_resolutions(force=True);desk.mark_live()
        except Exception:pass
        time.sleep(.25)
threading.Thread(target=marks,daemon=True).start()
runpy.run_path(sys.argv[1]+'/app/server.py',run_name='__main__')
''')
    with tempfile.TemporaryFile() as log:
        process=subprocess.Popen([sys.executable,str(wrapper),str(ROOT)],cwd=ROOT,env=env,stdout=log,stderr=log)
        try:
            for _ in range(100):
                if process.poll() is not None:log.seek(0);raise RuntimeError(log.read().decode())
                try:urllib.request.urlopen(base+'/health',timeout=.2);break
                except OSError:time.sleep(.1)
            else:raise RuntimeError('Fixture startup failed')
            with sync_playwright() as pw:
                browser=pw.chromium.launch(args=['--no-sandbox']);context=browser.new_context(viewport={'width':1440,'height':1000},locale='pt-BR')
                page=context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                page.goto(base,wait_until='domcontentloaded');page.wait_for_selector('#btn-polyweather');page.locator('#btn-polyweather').click()
                expect(page.locator('#polyweather-window')).to_be_visible();frame=page.frame_locator('#polyweather-frame')
                expect(frame.locator('[data-market]')).to_have_count(1);expect(frame.locator('#liveAsk')).to_have_text('40¢')
                frame.locator('#quantity').fill('100');frame.locator('#confirmPaper').check();frame.locator('#submitOrder').click()
                expect(frame.locator('#positionsBadge')).to_have_text('1');expect(frame.locator('#pnl')).to_contain_text('5,24')
                s=page.request.get(base+'/api/polyweather/wallet').json();assert s['pnl']==-5.24 and s['positions'][0]['token_id']=='102'
                # Read-only public quotes drive the actual backend mark loop.
                (temp/'book.json').write_text(json.dumps({'bid':'.6','ask':'.61'}))
                # Invalidate the fixture's short book cache through elapsed polling; production TTL is preserved.
                expect(frame.locator('#pnl')).to_contain_text('19,76',timeout=22000)
                frame.locator('[data-action="close"]').click();expect(frame.locator('#positionSubmit')).to_be_enabled(timeout=15000)
                frame.locator('#positionSubmit').click();expect(frame.locator('#positionsBadge')).to_have_text('0')
                s=page.request.get(base+'/api/polyweather/wallet').json();assert s['realized']==19.52
                frame.locator('#eventsTab').click();expect(frame.locator('#eventRows')).to_contain_text('COTAÇÃO CLOB')
                expect(frame.locator('#feeInfo')).to_contain_text('Gamma')
                # A second paper purchase is automatically settled from explicit final Gamma evidence.
                frame.locator('#yesSide').click();expect(frame.locator('#liveAsk')).to_have_text('61¢')
                frame.locator('#quantity').fill('100');frame.locator('#confirmPaper').check();frame.locator('#submitOrder').click()
                expect(frame.locator('#positionsBadge')).to_have_text('1')
                before_settlement=page.request.get(base+'/api/polyweather/wallet').json()
                (temp/'book.json').write_text(json.dumps({'bid':'.6','ask':'.61','resolved':True}))
                expect(frame.locator('#positionsBadge')).to_have_text('0',timeout=20000)
                frame.locator('#settlementsTab').click();expect(frame.locator('#settlementRows')).to_contain_text('Gamma · PAPER')
                settled=page.request.get(base+'/api/polyweather/wallet').json();assert len(settled['settlements'])==1
                assert abs(settled['cash']-before_settlement['cash']-100)<.000001
                expected_realized=settled['realized']
                page.request.post(base+'/api/polyweather/refresh',data={})
                assert page.request.get(base+'/api/polyweather/wallet').json()['cash']==settled['cash']
                expect(frame.locator('#gammaEvents')).to_contain_text('2026-11-30')

                frame.locator('#citySearch').fill('London');frame.locator('[data-city="london"]').click();expect(frame.locator('#cityName')).to_have_text('London')
                frame.locator('#gammaCitySearch').fill('Osaka');frame.locator('#searchGammaCity').click();expect(frame.locator('#cityName')).to_have_text('Osaka');expect(frame.locator('#cityDate')).to_contain_text('SOMENTE MERCADO GAMMA');expect(frame.locator('#currentTemp')).to_have_text('—')
                # Keyboard escape returns focus to the office; reopening preserves the same iframe.
                frame.locator('#citySearch').press('Escape');expect(page.locator('#polyweather-window')).not_to_be_visible()
                page.locator('#btn-polyweather').click();expect(frame.locator('#cityName')).to_have_text('Osaka')
                # The mobile entry point must work before opening the window, not just render inside it.
                page.locator('#polyweather-close').click()
                page.set_viewport_size({'width':390,'height':844})
                expect(page.locator('#btn-polyweather-mobile')).to_be_visible()
                page.locator('#btn-polyweather-mobile').click()
                expect(page.locator('#polyweather-window')).to_be_visible()
                for width in [390,768,1440]:
                    page.set_viewport_size({'width':width,'height':900});page.wait_for_timeout(120)
                    assert not page.evaluate('document.documentElement.scrollWidth>innerWidth'),f'Office overflow {width}'
                    child=page.locator('#polyweather-frame').content_frame
                    assert child.locator('body').evaluate('(el)=>el.ownerDocument.documentElement.scrollWidth<=el.ownerDocument.defaultView.innerWidth'),f'Terminal overflow {width}'
                shots=os.environ.get('VO_TEST_SCREENSHOTS')
                if shots:
                    out=Path(shots);out.mkdir(exist_ok=True,parents=True);page.screenshot(path=str(out/'office-fixture-terminal.png'))
                page.locator('#polyweather-close').click();expect(page.locator('#polyweather-window')).not_to_be_visible()
                assert page.locator('#btn-community-atelie').get_attribute('href')=='/community-editor.html'
                assert page.request.post(base+'/api/polyweather/paper',data={'action':'open'},headers={'Origin':'https://evil.example'}).status==403
                token=page.request.get(base+'/api/access/agent-token').json()['token'];auth={'Authorization':'Bearer '+token}
                assert page.request.get(base+'/api/polyweather/wallet',headers=auth).status==403
                assert page.request.post(base+'/api/polyweather/paper',data={},headers=auth).status==403
                assert page.request.get(base+'/api/polyweather/quote?token=999').status==400
                assert page.request.get(base+'/polyweather/server.py').status==404
                assert page.request.get(base+'/polyweather/data/paper.sqlite').status==404
                assert page.request.post(base+'/api/polyweather/paper',data={'action':'open_market'}).status==400
                page.goto(base+'/polyweather/index.html');expect(page.locator('#settlementsBadge')).to_have_text('1');assert page.request.get(base+'/api/polyweather/wallet').json()['realized']==expected_realized
                assert not errors,errors
                browser.close()
            print('PASS: office window, iframe same-origin, Gamma contracts, CLOB buy, bid-driven automatic P&L, close VWAP/official fee rule, automatic Gamma settlement exactly once, discovery, history, city change, Escape/reopen, 390/768/1440px, persistence, people-only access, cross-origin rejection, private file rejection. Fixtures only; no external orders or model calls.')
        finally:
            process.terminate()
            try:process.wait(timeout=8)
            except subprocess.TimeoutExpired:process.kill();process.wait()
