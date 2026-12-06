"""PolyWeather Paper Desk. Public data, local paper ledger, no external orders."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import copy
import json
import os
import sqlite3
import threading
import time
import urllib.parse
import urllib.request
import uuid

ROOT=Path(__file__).resolve().parent
DATA=Path(os.environ.get('PAPER_DATA_DIR',str(ROOT/'data')))
BASE='https://polyweather-liow.onrender.com'
MICRO=Decimal('1000000')
try:
    from .markets import MarketFeed, fresh, vwap, execution
except ImportError:
    from markets import MarketFeed, fresh, vwap, execution


def now():
    return datetime.now(timezone.utc).isoformat()


def number(value,low,high):
    if isinstance(value,bool):raise ValueError('Número inválido.')
    try:v=Decimal(str(value))
    except InvalidOperation:raise ValueError('Número inválido.') from None
    if not v.is_finite() or not Decimal(str(low))<=v<=Decimal(str(high)):
        raise ValueError(f'Valor deve estar entre {low} e {high}.')
    return v


def money(value):
    return int((value*MICRO).quantize(Decimal('1'),rounding=ROUND_HALF_UP))


class Ledger:
    def __init__(self,path):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True)
        self.lock=threading.RLock()
        with self.connect() as c:
            c.executescript('''CREATE TABLE IF NOT EXISTS wallet(id INTEGER PRIMARY KEY,cash INTEGER,initial INTEGER);
CREATE TABLE IF NOT EXISTS positions(id TEXT PRIMARY KEY,city TEXT,target_date TEXT,bucket TEXT,side TEXT,qty TEXT,entry TEXT,mark TEXT,fee INTEGER,cost INTEGER,opened TEXT,marked TEXT,status TEXT,realized INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT,at TEXT,kind TEXT,position TEXT,description TEXT,cash INTEGER,equity INTEGER);
CREATE TABLE IF NOT EXISTS requests(id TEXT PRIMARY KEY,result TEXT);
INSERT OR IGNORE INTO wallet VALUES(1,10000000000,10000000000);''')
            columns={r[1] for r in c.execute('PRAGMA table_info(positions)')}
            for column,default in {'token_id':'','market_id':'','condition_id':'','event_slug':'','mark_source':'manual','entry_source':'manual','quote_at':'','quote_error':'','fee_model':'hypothetical','entry_fee_detail':'{}','exit_fee_detail':'{}','settlement_state':'not_checked','settlement_note':'','settlement_checked_at':'','resolution_detail':'{}'}.items():
                if column not in columns:c.execute(f"ALTER TABLE positions ADD COLUMN {column} TEXT NOT NULL DEFAULT '{default}'")
            if not c.execute('SELECT 1 FROM events LIMIT 1').fetchone():
                c.execute('INSERT INTO events(at,kind,description,cash,equity) VALUES(?,?,?,?,?)',(now(),'initial','Capital virtual inicial',10000000000,10000000000))

    @contextmanager
    def connect(self):
        c=sqlite3.connect(self.path,timeout=10);c.row_factory=sqlite3.Row
        try:
            with c:yield c
        finally:c.close()

    def snapshot(self,c=None):
        if c is None:
            with self.lock,self.connect() as conn:return self.snapshot(conn)
        w=dict(c.execute('SELECT * FROM wallet WHERE id=1').fetchone())
        positions=[];value=0;cost=0
        for raw in c.execute("SELECT * FROM positions WHERE status='open' ORDER BY opened DESC"):
            p=dict(raw);marked=money(Decimal(p['qty'])*Decimal(p['mark']));value+=marked;cost+=p['cost']
            p.update(qty=float(p['qty']),entry=float(p['entry']),mark=float(p['mark']),marketValue=marked/1e6,unrealized=(marked-p['cost'])/1e6,fee=p['fee']/1e6,cost=p['cost']/1e6,markSource=p['mark_source'],quoteStale=(p['mark_source']=='CLOB' and (bool(p['quote_error']) or not fresh({'timestamp':p['quote_at']}))))
            positions.append(p)
        realized=c.execute("SELECT COALESCE(SUM(realized),0) FROM positions WHERE status='closed'").fetchone()[0]
        equity=w['cash']+value
        events=[dict(r) for r in c.execute('SELECT * FROM events ORDER BY id DESC LIMIT 1000')][::-1]
        for e in events:
            e['pnl']=(e['equity']-w['initial'])/1e6;e['cash']/=1e6;e['equity']/=1e6
        settled=[]
        for row in c.execute("SELECT * FROM positions WHERE status='closed' AND resolution_detail!='{}' ORDER BY marked DESC LIMIT 100"):
            p=dict(row);evidence=json.loads(p['resolution_detail'])
            settled.append({'id':p['id'],'city':p['city'],'date':p['target_date'],'bucket':p['bucket'],'side':p['side'],
                'qty':float(p['qty']),'payout':float(p['mark']),'credit':money(Decimal(p['qty'])*Decimal(p['mark']))/1e6,
                'realized':p['realized']/1e6,'at':p['marked'],'evidence':evidence,'source':'Gamma'})
        return {'cash':w['cash']/1e6,'initial':w['initial']/1e6,'equity':equity/1e6,'positionValue':value/1e6,
                'realized':realized/1e6,'unrealized':(value-cost)/1e6,'pnl':(equity-w['initial'])/1e6,
                'positions':positions,'events':events,'settlements':settled,'mode':'paper-live-and-manual','hummingbotConnected':False}

    def transact(self,body):
        if not isinstance(body,dict):raise ValueError('Envie um objeto JSON.')
        request_id=body.get('requestId')
        if not isinstance(request_id,str) or len(request_id)>60 or not request_id.isalnum():raise ValueError('ID de requisição inválido.')
        with self.lock,self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            previous=c.execute('SELECT result FROM requests WHERE id=?',(request_id,)).fetchone()
            if previous:return self.snapshot(c)
            action=body.get('action');at=now()
            if action=='open':
                if body.get('confirmPaper') is not True:raise ValueError('Confirme que a operação é simulada.')
                city,bucket,date,side=[body.get(k) for k in ('city','bucket','targetDate','side')]
                if (not all(isinstance(v,str) for v in (city,bucket,date,side)) or not 1<=len(city)<=60 or not 1<=len(bucket)<=100 or side not in ('YES','NO')):raise ValueError('Contrato inválido.')
                try:datetime.strptime(date,'%Y-%m-%d')
                except ValueError:raise ValueError('Data do contrato inválida.') from None
                qty=number(body.get('qty'),'.000001','1000000').quantize(Decimal('.000001'))
                price=number(body.get('price'),'.000001','1')
                bps=number(body.get('feeBps',10),0,500)
                gross=money(qty*price);fee=money(number(body['_officialFee'],0,'1000000')) if '_officialFee' in body else money(qty*price*bps/10000);cost=gross+fee
                cash=c.execute('SELECT cash FROM wallet WHERE id=1').fetchone()[0]
                if cost>cash:raise ValueError('Saldo virtual insuficiente.')
                if c.execute("SELECT COUNT(*) FROM positions WHERE status='open'").fetchone()[0]>=100:raise ValueError('Limite de 100 posições abertas.')
                pid=uuid.uuid4().hex
                mark=number(body.get('_initialMark',price),0,1)
                c.execute('INSERT INTO positions(id,city,target_date,bucket,side,qty,entry,mark,fee,cost,opened,marked,status,realized) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(pid,city,date,bucket,side,str(qty),str(price),str(mark),fee,cost,at,at,'open',0))
                meta=body.get('_metadata')
                if meta:
                    c.execute('UPDATE positions SET token_id=?,market_id=?,condition_id=?,event_slug=?,mark_source=?,entry_source=?,quote_at=? WHERE id=?',
                        (meta['token'],meta['marketId'],meta['conditionId'],meta['eventSlug'],'CLOB','CLOB',meta['timestamp'],pid))
                if body.get('_feeDetail'):
                    c.execute("UPDATE positions SET fee_model='gamma',entry_fee_detail=? WHERE id=?",(json.dumps(body['_feeDetail']),pid))
                c.execute('UPDATE wallet SET cash=cash-? WHERE id=1',(cost,))
                desc=f'{side} · {city} · {bucket} · {qty} @ {price} · taxa '+('Gamma' if body.get('_feeDetail') else 'hipotética')+f' US$ {fee/1e6:.5f} · '+('CLOB / paper VWAP' if meta else 'manual')
            elif action in ('mark','close'):
                pid=body.get('positionId')
                if not isinstance(pid,str):raise ValueError('Posição inválida.')
                p=c.execute("SELECT * FROM positions WHERE id=? AND status='open'",(pid,)).fetchone()
                if not p:raise ValueError('Posição já encerrada ou inexistente.')
                price=number(body.get('price'),0,1)
                gross=money(Decimal(p['qty'])*price)
                if action=='mark':
                    c.execute('UPDATE positions SET mark=?,marked=? WHERE id=?',(str(price),at,pid))
                    c.execute("UPDATE positions SET mark_source='manual',quote_at='',quote_error='' WHERE id=?",(pid,))
                    desc=f'Marcação manual · {p["city"]} · {p["bucket"]} → {price}'
                else:
                    if body.get('confirmPaper') is not True:raise ValueError('Confirme o encerramento simulado.')
                    bps=number(body.get('feeBps',10),0,500);fee=money(number(body['_officialFee'],0,'1000000')) if '_officialFee' in body else money(Decimal(p['qty'])*price*bps/10000)
                    realized=gross-fee-p['cost']
                    c.execute("UPDATE positions SET mark=?,marked=?,status='closed',realized=? WHERE id=?",(str(price),at,realized,pid))
                    if body.get('_feeDetail'):c.execute('UPDATE positions SET exit_fee_detail=? WHERE id=?',(json.dumps(body['_feeDetail']),pid))
                    c.execute('UPDATE wallet SET cash=cash+? WHERE id=1',(gross-fee,))
                    desc=f'Encerramento '+('CLOB / paper VWAP' if body.get('_marketClose') else 'manual')+f' · {p["city"]} · P&L líquido US$ {realized/1e6:.4f}'
            else:raise ValueError('Ação inválida.')
            snap=self.snapshot(c)
            c.execute('INSERT INTO events(at,kind,position,description,cash,equity) VALUES(?,?,?,?,?,?)',(at,action,pid,desc,money(Decimal(str(snap['cash']))),money(Decimal(str(snap['equity'])))))
            c.execute('INSERT INTO requests VALUES(?,?)',(request_id,'ok'))
            return self.snapshot(c)


    def mark_quotes(self,quotes):
        with self.lock,self.connect() as c:
            c.execute('BEGIN IMMEDIATE');changed=0;at=now()
            for pid,quote in quotes.items():
                p=c.execute("SELECT * FROM positions WHERE id=? AND status='open' AND mark_source='CLOB'",(pid,)).fetchone()
                if not p:continue
                if not fresh(quote) or quote.get('bid') is None:
                    c.execute('UPDATE positions SET quote_error=? WHERE id=?',(quote.get('error') or 'Livro sem bid atual; última marcação preservada.',pid));continue
                mark=number(quote['bid'],0,1)
                if mark!=Decimal(p['mark']):changed+=1
                c.execute("UPDATE positions SET mark=?,marked=?,quote_at=?,quote_error='' WHERE id=?",(str(mark),at,quote['timestamp'],pid))
            if changed:
                snap=self.snapshot(c)
                c.execute('INSERT INTO events(at,kind,description,cash,equity) VALUES(?,?,?,?,?)',
                    (at,'quote',f'CLOB · marcação indicativa no melhor bid · {changed} posições',money(Decimal(str(snap['cash']))),money(Decimal(str(snap['equity'])))))


    def apply_resolutions(self,checks):
        settled=0
        with self.lock,self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            for pid,market in checks.items():
                p=c.execute("SELECT * FROM positions WHERE id=? AND status='open'",(pid,)).fetchone()
                if not p or not p['token_id']:continue
                r=market.get('resolution') or {};checked=now()
                if market.get('stale') or market.get('error'):
                    c.execute("UPDATE positions SET settlement_state='unavailable',settlement_note=?,settlement_checked_at=? WHERE id=?",(market.get('error') or 'Gamma indisponível.',checked,pid));continue
                identity=(str(market.get('id'))==p['market_id'] and market.get('conditionId')==p['condition_id'] and market.get('tokens',{}).get(p['side'])==p['token_id'])
                if not identity:
                    c.execute("UPDATE positions SET settlement_state='identity_error',settlement_note='Identidade Gamma divergente; liquidação bloqueada.',settlement_checked_at=? WHERE id=?",(checked,pid));continue
                if not r.get('final'):
                    c.execute('UPDATE positions SET settlement_state=?,settlement_note=?,settlement_checked_at=? WHERE id=?',(str(r.get('status') or 'pending'),str(r.get('reason') or 'Aguardando resultado final.'),checked,pid));continue
                # The complete final binary evidence and outcome identity are required atomically.
                payouts=r.get('payouts',{})
                if r.get('closed') is not True or r.get('source')!='Gamma' or r.get('gammaMarketId')!=p['market_id'] or r.get('conditionId')!=p['condition_id']:continue
                if set(payouts)!={'YES','NO'} or sorted(str(v) for v in payouts.values())!=['0','1']:continue
                payout=number(payouts[p['side']],0,1);credit=money(Decimal(p['qty'])*payout);realized=credit-p['cost'];at=now()
                evidence={**r,'tokenId':p['token_id'],'marketId':p['market_id'],'side':p['side'],'payout':str(payout),'paperOnly':True,'redemptionFee':'0','networkGasSimulated':False}
                c.execute("UPDATE positions SET status='closed',mark=?,marked=?,realized=?,mark_source='Gamma',quote_error='',settlement_state='settled',settlement_note='Liquidação paper pelo resultado final informado na Gamma.',settlement_checked_at=?,resolution_detail=? WHERE id=?",(str(payout),at,realized,checked,json.dumps(evidence),pid))
                c.execute('UPDATE wallet SET cash=cash+? WHERE id=1',(credit,));settled+=1
                snap=self.snapshot(c)
                c.execute('INSERT INTO events(at,kind,position,description,cash,equity) VALUES(?,?,?,?,?,?)',
                    (at,'settlement',pid,f'Liquidação PAPER · Gamma · {p["city"]} · {p["bucket"]} · {p["side"]} → {payout} · crédito US$ {credit/1e6:.5f} · sem resgate real',money(Decimal(str(snap['cash']))),money(Decimal(str(snap['equity'])))))
        return settled


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None


def upstream(path):
    req=urllib.request.Request(BASE+path,headers={'Accept':'application/json','User-Agent':'PolyWeather-PaperDesk/1.0'})
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=45) as response:
        data=response.read(5_000_001)
    if len(data)>5_000_000:raise ValueError('Resposta muito grande.')
    result=json.loads(data)
    if not isinstance(result,dict):raise ValueError('Resposta inválida.')
    return result


class Feed:
    def __init__(self):
        self.lock=threading.RLock();self.refreshing=False;self.last=0;self.city_cache={}
        self.data={'health':None,'cities':[],'scan':None,'errors':{},'received':{}}

    def snapshot(self):
        with self.lock:return {**copy.deepcopy(self.data),'refreshing':self.refreshing,'serverTime':now(),'pollSeconds':60}

    def refresh(self):
        with self.lock:
            if self.refreshing or time.monotonic()-self.last<20:return False
            self.refreshing=True;self.last=time.monotonic()
        def work():
            paths={'health':'/healthz','cities':'/api/cities','scan':'/api/scan/terminal'}
            def fetch(key,path):
                try:
                    data=upstream(path)
                    if key=='cities':data=data.get('cities',[])
                    with self.lock:self.data[key]=data;self.data['received'][key]=now();self.data['errors'].pop(key,None)
                except Exception:
                    with self.lock:self.data['errors'][key]='Fonte indisponível. Última resposta preservada, se houver.'
            try:
                with ThreadPoolExecutor(max_workers=3) as pool:list(pool.map(lambda kv:fetch(*kv),paths.items()))
            finally:
                with self.lock:self.refreshing=False
        threading.Thread(target=work,daemon=True,name='polyweather-feed').start();return True

    def city(self,name):
        with self.lock:
            allowed={c.get('name') for c in self.data['cities']}
            if name not in allowed:raise ValueError('Cidade desconhecida.')
            cached=self.city_cache.get(name)
            if cached and time.monotonic()-cached[0]<60:return cached[1]
        result=upstream('/api/city/'+urllib.parse.quote(name,safe='')+'/summary')
        with self.lock:self.city_cache[name]=(time.monotonic(),result)
        return result


class Desk:
    def __init__(self,data_dir,autostart=True):
        self.ledger=Ledger(Path(data_dir)/'paper.sqlite');self.feed=Feed();self.markets=MarketFeed();self.trade_lock=threading.RLock();self.sync_lock=threading.Lock();self.automation={'lastAttempt':None,'lastSuccess':None,'error':None,'checked':0,'settled':0,'running':False}
        for p in self.ledger.snapshot()['positions']:self.markets.register_position(p)
        if autostart:threading.Thread(target=self.loop,daemon=True,name='polyweather-desk').start()

    def loop(self):
        last=0
        while True:
            if time.monotonic()-last>=60:
                self.feed.refresh();last=time.monotonic()
                self.sync_resolutions()
            try:self.mark_live()
            except Exception:pass  # Quote timestamps still age into stale; never invent a replacement mark.
            time.sleep(15)

    def sync_resolutions(self,force=False):
        if not self.sync_lock.acquire(blocking=False):return
        self.automation.update(lastAttempt=now(),running=True)
        try:
            with self.trade_lock:
                positions=[p for p in self.ledger.snapshot()['positions'] if p.get('token_id')]
                groups={}
                for p in positions:self.markets.register_position(p);groups.setdefault(p['market_id'],p['token_id'])
                def check(item):return item[0],self.markets.detail(item[1],force=force)
                with ThreadPoolExecutor(max_workers=6) as pool:details=dict(pool.map(check,groups.items()))
                checks={p['id']:details[p['market_id']] for p in positions};settled=self.ledger.apply_resolutions(checks)
                failures=sum(bool(m.get('stale')) for m in details.values())
                self.automation.update(lastSuccess=now() if not failures else self.automation['lastSuccess'],
                    error=f'{failures} mercados sem confirmação Gamma; posições preservadas.' if failures else None,checked=len(checks),settled=settled)
        except Exception:self.automation['error']='Verificação Gamma falhou. Nenhum resultado foi presumido.'
        finally:self.automation['running']=False;self.sync_lock.release()

    def mark_live(self):
        positions=[p for p in self.ledger.snapshot()['positions'] if p.get('mark_source')=='CLOB']
        def quote(p):
            self.markets.register_position(p);return p['id'],self.markets.book(p['token_id'])
        if positions:
            with ThreadPoolExecutor(max_workers=6) as pool:quotes=dict(pool.map(quote,positions))
            self.ledger.mark_quotes(quotes)

    def get(self,path,query):
        value=lambda k:(query.get(k) or [''])[0]
        if path=='/feed':return self.feed.snapshot()
        if path in ('/wallet','/export'):return {**self.ledger.snapshot(),'automation':dict(self.automation)}
        if path=='/city':return self.feed.city(value('name'))
        if path in ('/markets','/discover'):
            city=value('city')
            return self.markets.discover(city) if path=='/discover' else self.markets.event(city,value('date'))
        if path=='/quote':
            token=value('token');book=self.markets.book(token);detail=self.markets.detail(token)
            return {**book,'feePolicy':detail.get('feePolicy'),'marketClosed':detail.get('closed'),'resolution':detail.get('resolution')}
        raise ValueError('Rota desconhecida.')

    def post(self,path,body):
        if path=='/refresh':
            self.feed.refresh();threading.Thread(target=self.sync_resolutions,kwargs={'force':True},daemon=True).start();return {'ok':True}
        if path!='/paper':raise ValueError('Rota desconhecida.')
        if not isinstance(body,dict):raise ValueError('Envie um objeto JSON.')
        with self.trade_lock:
            request_id=body.get('requestId')
            if isinstance(request_id,str):
                with self.ledger.connect() as c:
                    if c.execute('SELECT 1 FROM requests WHERE id=?',(request_id,)).fetchone():return self.ledger.snapshot(c)
            action=body.get('action')
            # Internal pricing metadata is never accepted from a browser.
            clean={k:v for k,v in body.items() if not k.startswith('_')}
            if action=='open_market':
                catalog=self.markets.event(body.get('city'),body.get('targetDate'))
                market=next((m for m in catalog['markets'] if m['id']==body.get('marketId')),None)
                if catalog.get('stale') or not market:raise ValueError('Mercado não encontrado em catálogo Gamma atual para cidade e data exatas.')
                if not market['active'] or market['closed'] or not market['acceptingOrders'] or not market['orderBook']:raise ValueError('Mercado fechado ou sem aceitação de ordens. Compra paper ao livro bloqueada.')
                side=body.get('side')
                if side not in ('YES','NO'):raise ValueError('Lado inválido.')
                token=market['tokens'][side];book=self.markets.book(token,force=True)
                qty=number(body.get('qty'),'.000001','1000000').quantize(Decimal('.000001'))
                if book.get('minSize') is not None and qty<number(book['minSize'],0,'1000000'):raise ValueError('Quantidade abaixo do mínimo publicado no livro.')
                detail=self.markets.detail(token,force=True)
                if detail.get('stale') or not detail.get('active') or detail.get('closed') or not detail.get('acceptingOrders') or not detail.get('orderBook'):raise ValueError('Estado/taxas atuais do mercado não confirmados na Gamma.')
                fill=execution(book,'BUY',qty,detail.get('feePolicy') or {});entry=fill['price'];limit=number(body.get('maxPrice'),'.000001',1)
                if body.get('maxDebit') is not None and fill['gross']+fill['fee']>number(body['maxDebit'],0,'1000000')+Decimal('.000001'):raise ValueError('Débito com a taxa Gamma excede o confirmado. Atualize a boleta.')
                clean.update(_officialFee=str(fill['fee']),_feeDetail=fill['detail'])
                if entry>limit:raise ValueError('Preço mudou ou profundidade exige preço maior que o confirmado. Atualize a cotação.')
                if book.get('bid') is None:raise ValueError('Sem bid para marcação inicial. Compra paper bloqueada.')
                clean.update(action='open',bucket=market['bucket'],price=str(entry),_initialMark=book['bid'],
                    _metadata={'token':token,'marketId':market['id'],'conditionId':market['conditionId'],'eventSlug':market['eventSlug'],'timestamp':book['timestamp']})
            elif action in ('close_market','mark','close'):
                position=next((p for p in self.ledger.snapshot()['positions'] if p['id']==body.get('positionId')),None)
                if not position:raise ValueError('Posição já encerrada ou inexistente.')
                if action=='close_market':
                    if not position.get('token_id'):raise ValueError('Posição manual não possui token verificado.')
                    self.markets.register_position(position);book=self.markets.book(position['token_id'],force=True)
                    detail=self.markets.detail(position['token_id'],force=True)
                    if detail.get('stale') or detail.get('closed'):raise ValueError('Gamma indisponível ou mercado fechado. Aguarde a verificação de liquidação paper.')
                    fill=execution(book,'SELL',position['qty'],detail.get('feePolicy') or {});exit_price=fill['price']
                    if body.get('minProceeds') is not None and fill['gross']-fill['fee']<number(body['minProceeds'],0,'1000000')-Decimal('.000001'):raise ValueError('Recebimento líquido abaixo do confirmado. Atualize a cotação.')
                    clean.update(_officialFee=str(fill['fee']),_feeDetail=fill['detail'])
                    if exit_price<number(body.get('minPrice'),0,1):raise ValueError('Bid mudou abaixo do preço confirmado. Reabra para atualizar a cotação.')
                    clean.update(action='close',price=str(exit_price),_marketClose=True)
                elif position.get('mark_source')=='CLOB':raise ValueError('Posição CLOB usa marcação automática. Encerre pelo livro ou aguarde uma cotação válida.')
            result=self.ledger.transact(clean)
            for p in result['positions']:self.markets.register_position(p)
            return result


def serve():
    desk=Desk(DATA)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def json(self,value,code=200):
            raw=json.dumps(value,ensure_ascii=False,allow_nan=False).encode()
            self.send_response(code);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Content-Length',str(len(raw)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self.wfile.write(raw)
        def do_GET(self):
            parsed=urllib.parse.urlsplit(self.path)
            try:
                if parsed.path.startswith('/api/'):return self.json(desk.get(parsed.path[4:],urllib.parse.parse_qs(parsed.query)))
                assets={'/':'index.html','/index.html':'index.html','/style.css':'style.css','/app.js':'app.js','/market-ui.js':'market-ui.js'}
                if parsed.path not in assets:return self.json({'error':'Não encontrado.'},404)
                file=ROOT/assets[parsed.path];raw=file.read_bytes();self.send_response(200);self.send_header('Content-Type',{'html':'text/html; charset=utf-8','css':'text/css','js':'application/javascript'}[file.suffix[1:]]);self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
            except (BrokenPipeError,ConnectionResetError):return
            except ValueError as e:self.json({'error':str(e)},400)
            except Exception:self.json({'error':'Não foi possível consultar a fonte. Tente novamente.'},502)
        def do_POST(self):
            origin=self.headers.get('Origin')
            if origin and urllib.parse.urlsplit(origin).netloc!=self.headers.get('Host'):return self.json({'error':'Origem não permitida.'},403)
            try:
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=16384:return self.json({'error':'Corpo inválido.'},400)
                body=json.loads(self.rfile.read(length))
                return self.json(desk.post(self.path[4:] if self.path.startswith('/api/') else '',body))
            except (BrokenPipeError,ConnectionResetError):return
            except (ValueError,TypeError,InvalidOperation) as e:self.json({'error':str(e) if isinstance(e,ValueError) else 'Entrada inválida.'},400)
            except Exception:self.json({'error':'Falha ao gravar a carteira. Consulte o saldo antes de tentar novamente.'},500)
    port=int(os.environ.get('PORT','8092'));print(f'Paper Desk ready on 0.0.0.0:{port}',flush=True)
    ThreadingHTTPServer(('0.0.0.0',port),Handler).serve_forever()


if __name__=='__main__':serve()
