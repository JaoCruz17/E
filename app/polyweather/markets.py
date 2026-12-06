"""Public Gamma discovery and CLOB books. Never sends an order or private credential."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import copy
import json
import re
import threading
import time
import unicodedata
import urllib.parse
import urllib.request

GAMMA='https://gamma-api.polymarket.com'
CLOB='https://clob.polymarket.com'


def now():return datetime.now(timezone.utc).isoformat()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None


def public_json(base,path):
    if base not in (GAMMA,CLOB) or not path.startswith('/'):raise ValueError('Fonte inválida.')
    request=urllib.request.Request(base+path,headers={'Accept':'application/json','User-Agent':'PolyWeather-PaperDesk/1.1'})
    with urllib.request.build_opener(NoRedirect()).open(request,timeout=15) as response:raw=response.read(5_000_001)
    if len(raw)>5_000_000:raise ValueError('Resposta muito grande.')
    return json.loads(raw)


def array(value):
    if isinstance(value,str):
        try:value=json.loads(value)
        except ValueError:return []
    return value if isinstance(value,list) else []


def decimal(value,low=0,high=None):
    if isinstance(value,bool):raise ValueError('Valor inválido.')
    try:d=Decimal(str(value))
    except InvalidOperation:raise ValueError('Valor inválido.') from None
    if not d.is_finite() or d<low or (high is not None and d>high):raise ValueError('Valor fora do limite.')
    return d


def price(value):
    try:return float(decimal(value,0,1))
    except ValueError:return None


def iso_book(value):
    try:
        if isinstance(value,str) and not value.isdigit():return datetime.fromisoformat(value.replace('Z','+00:00')).astimezone(timezone.utc).isoformat()
        return datetime.fromtimestamp(float(value)/1000,timezone.utc).isoformat()
    except (ValueError,TypeError,OverflowError):return None


def fresh(quote):
    if quote.get('stale') or quote.get('error') or not quote.get('timestamp'):return False
    age=(datetime.now(timezone.utc)-datetime.fromisoformat(quote['timestamp'])).total_seconds()
    return -30<=age<=90


def levels(raw,reverse=False):
    good=[]
    for level in array(raw):
        if not isinstance(level,dict):continue
        try:p=decimal(level.get('price'),0,1);q=decimal(level.get('size'))
        except ValueError:continue
        if q>0:good.append({'price':str(p),'size':str(q)})
    return sorted(good,key=lambda r:Decimal(r['price']),reverse=reverse)


def vwap(book,side,quantity):
    if not fresh(book):raise ValueError('Livro indisponível ou com mais de 90 s. Aguarde nova cotação.')
    remaining=decimal(quantity,Decimal('.000001'),Decimal('1000000'));total=Decimal(0);qty=remaining
    selected=levels(book.get('asks' if side=='BUY' else 'bids'),reverse=side!='BUY')
    for level in selected:
        take=min(remaining,Decimal(level['size']));total+=take*Decimal(level['price']);remaining-=take
        if remaining<=0:return total/qty
    raise ValueError('Profundidade insuficiente para simular a quantidade inteira. Reduza os contratos.')



def fee_policy(m):
    """Only the documented exponent-1 taker curve; unknown rules block paper fills."""
    result={'known':False,'source':'Gamma','checkedAt':now(),'enabled':m.get('feesEnabled'),
            'rate':None,'exponent':None,'formula':'shares × rate × p × (1 − p)',
            'precision':5,'reason':'Regra de taxa não confirmada na Gamma.'}
    if m.get('feesEnabled') is False:
        return {**result,'known':True,'enabled':False,'rate':'0','exponent':1,'reason':None}
    schedule=m.get('feeSchedule')
    if m.get('feesEnabled') is not True or not isinstance(schedule,dict):return result
    try:
        rate=decimal(schedule.get('rate'),0,1);exponent=decimal(schedule.get('exponent'),0,10)
        if exponent!=1 or not isinstance(schedule.get('takerOnly'),bool):raise ValueError('Curva não suportada.')
    except ValueError:return {**result,'reason':'Parâmetros de taxa ausentes ou curva diferente de expoente 1; operação automática bloqueada.'}
    return {**result,'known':True,'enabled':True,'rate':str(rate),'exponent':1,'takerOnly':schedule['takerOnly'],'reason':None}


def execution(book,side,quantity,policy):
    if not policy.get('known'):raise ValueError(policy.get('reason') or 'Taxa oficial não confirmada.')
    if not fresh(book):raise ValueError('Livro indisponível ou atrasado.')
    rate=decimal(policy.get('rate'),0,1)
    qty=decimal(quantity,Decimal('.000001'),Decimal('1000000'));remaining=qty;gross=Decimal(0);fee=Decimal(0);fills=[]
    for level in levels(book.get('asks' if side=='BUY' else 'bids'),reverse=side!='BUY'):
        p=Decimal(level['price']);take=min(remaining,Decimal(level['size']))
        part=(take*rate*p*(1-p)).quantize(Decimal('.00001'),rounding=ROUND_HALF_UP)
        fills.append({'price':str(p),'qty':str(take),'fee':str(part)});gross+=take*p;fee+=part;remaining-=take
        if remaining<=0:return {'price':gross/qty,'gross':gross,'fee':fee,'detail':{'policy':policy,'fills':fills,'side':side,'source':'Gamma + CLOB','rounding':'5 decimals per aggregated price level'}}
    raise ValueError('Profundidade insuficiente para a quantidade inteira.')


def resolution_evidence(m):
    status=str(m.get('resolutionStatus') or '').lower();uma=str(m.get('umaResolutionStatus') or '').lower()
    history=[str(v).lower() for v in array(m.get('umaResolutionStatuses'))]
    current_uma=uma or (history[-1] if history else '')
    result={'final':False,'status':status or current_uma or 'unknown','payouts':{},'source':'Gamma','checkedAt':now(),
            'closed':m.get('closed') is True,'reason':'Aguardando resolução final explícita na Gamma.'}
    if m.get('closed') is not True or m.get('acceptingOrders') is not False:return result
    if current_uma and current_uma!='resolved':return {**result,'reason':'Resolução pendente, proposta ou contestada; sem liquidação paper.'}
    final=status=='resolved' if m.get('version')=='v2' else (status=='resolved' or current_uma=='resolved')
    if not final or (status and status not in ('resolved',)) :return result
    labels=[str(v).strip().upper() for v in array(m.get('outcomes'))];prices=array(m.get('outcomePrices'))
    if len(labels)!=2 or set(labels)!={'YES','NO'} or len(prices)!=2:return result
    try:values=[decimal(v,0,1) for v in prices]
    except ValueError:return result
    if sorted(values)!=[Decimal(0),Decimal(1)]:return {**result,'reason':'Resultado sem vetor binário final 0/1. Reembolso ou resultado ambíguo exige conferência.'}
    return {**result,'final':True,'payouts':dict(zip(labels,['1' if v==1 else '0' for v in values])),'reason':None,
            'gammaMarketId':str(m.get('id')),'conditionId':m.get('conditionId'),'closedTime':m.get('closedTime'),
            'updatedAt':m.get('updatedAt'),'resolutionStatus':status,'umaResolutionStatus':current_uma}


def city_key(value):
    plain=unicodedata.normalize('NFKD',str(value)).encode('ascii','ignore').decode().lower()
    key=re.sub(r'[^a-z0-9]','',plain)
    return {'newyork':'nyc','newyorkcity':'nyc','washington':'washingtondc'}.get(key,key)


def event_identity(event,city):
    slug=event.get('slug') if isinstance(event,dict) else None
    if not isinstance(slug,str):return None
    match=re.fullmatch(r'highest-temperature-in-(.+)-on-([a-z]+)-(\d{1,2})-(\d{4})',slug)
    if not match:return None
    title_city=re.match(r'^Highest temperature in (.+?) on ',str(event.get('title') or ''),re.I)
    if city_key(match[1])!=city_key(city) and (not title_city or city_key(title_city[1])!=city_key(city)):return None
    months=('january','february','march','april','may','june','july','august','september','october','november','december')
    try:date=datetime(int(match[4]),months.index(match[2])+1,int(match[3])).date().isoformat()
    except (ValueError,OverflowError):return None
    return {'slug':slug,'title':str(event.get('title') or slug),'date':date,'closed':event.get('closed') is True,
            'active':event.get('active') is True,'source':'Gamma'}

def normalize_market(m,event,city,date):
    if m.get('version') not in (None,'v1','v2'):return None
    outcomes=[str(s).upper() for s in array(m.get('outcomes'))]
    ids=array(m.get('positionIds')) if m.get('version')=='v2' else array(m.get('clobTokenIds'))
    prices=array(m.get('outcomePrices'))
    if not isinstance(m.get('id'),(str,int)) or not {'YES','NO'}.issubset(outcomes) or len(ids)!=len(outcomes):return None
    tokens={side:str(ids[outcomes.index(side)]) for side in ('YES','NO')}
    if not all(re.fullmatch(r'\d{1,100}',t) for t in tokens.values()):return None
    return {'id':str(m['id']),'conditionId':m.get('conditionId'),'city':city,'targetDate':date,
            'bucket':str(m.get('groupItemTitle') or m.get('question') or '')[:150],
            'question':str(m.get('question') or '')[:500],'slug':m.get('slug'),'eventSlug':event['slug'],
            'tokens':tokens,'gammaPrices':{side:price(prices[outcomes.index(side)]) if len(prices)>outcomes.index(side) else None for side in tokens},
            'gammaBid':price(m.get('bestBid')),'gammaAsk':price(m.get('bestAsk')),'updatedAt':m.get('updatedAt'),
            'active':m.get('active') is True,'closed':m.get('closed') is True,
            'acceptingOrders':m.get('acceptingOrders') is True,'orderBook':m.get('enableOrderBook') is True,
            'volume':m.get('volumeNum'),'liquidity':m.get('liquidityNum'),'feesEnabled':m.get('feesEnabled'),
            'feeSchedule':m.get('feeSchedule'),'feePolicy':fee_policy(m),'resolution':resolution_evidence(m),'source':'Gamma','version':m.get('version')}


class MarketFeed:
    def __init__(self):
        self.lock=threading.RLock();self.events={};self.tokens={};self.books={};self.discoveries={};self.details={}

    def event(self,city,date):
        if not isinstance(city,str) or not re.fullmatch(r'[\w .-]{1,60}',city):raise ValueError('Cidade inválida.')
        if not isinstance(date,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',date):raise ValueError('Data inválida.')
        try:day=datetime.strptime(date,'%Y-%m-%d')
        except ValueError:raise ValueError('Data inválida.') from None
        plain=unicodedata.normalize('NFKD',city).encode('ascii','ignore').decode().lower().strip()
        alias={'new york':'nyc','new york city':'nyc','buenos aires':'buenos-aires','sao paulo':'sao-paulo','hong kong':'hong-kong','kuala lumpur':'kuala-lumpur','los angeles':'los-angeles','san francisco':'san-francisco','washington dc':'washington-dc','washington d.c.':'washington-dc'}.get(plain,plain.replace(' ','-'))
        months=('january','february','march','april','may','june','july','august','september','october','november','december')
        slug=f'highest-temperature-in-{alias}-on-{months[day.month-1]}-{day.day}-{day.year}'
        key=(city,date)
        with self.lock:
            cached=self.events.get(key)
            if cached and time.monotonic()-cached[0]<30:return copy.deepcopy(cached[1])
        try:
            data=public_json(GAMMA,'/events?'+urllib.parse.urlencode({'slug':slug}))
            if not isinstance(data,list):raise ValueError('Catálogo inválido.')
            exact=next((e for e in data if isinstance(e,dict) and e.get('slug')==slug),None)
            discovery_note=None
            if exact is None:
                found=self.discover(city)
                candidates=[e for e in found['events'] if e['date']==date]
                if len(candidates)==1:
                    slug=candidates[0]['slug'];data=public_json(GAMMA,'/events?'+urllib.parse.urlencode({'slug':slug}))
                    exact=next((e for e in data if isinstance(e,dict) and e.get('slug')==slug and event_identity(e,city) and event_identity(e,city)['date']==date),None)
                elif len(candidates)>1:discovery_note='Mais de um evento coincide com cidade/data. Vínculo automático bloqueado por ambiguidade.'
                elif found.get('stale'):raise ValueError('Busca Gamma indisponível.')

            markets=[n for m in array(exact.get('markets')) if isinstance(m,dict) and (n:=normalize_market(m,exact,city,date))] if exact else []
            result={'city':city,'targetDate':date,'eventSlug':slug,'title':exact.get('title') if exact else None,
                    'markets':markets,'source':'Gamma','receivedAt':now(),'stale':False,'error':None,
                    'message':None if markets else discovery_note or 'Nenhum evento exato de máxima diária encontrado para esta cidade e data. Não houve associação aproximada.'}
            with self.lock:
                if len(self.events)>200:self.events.pop(next(iter(self.events)))
                self.events[key]=(time.monotonic(),result)
                for market in markets:
                    for side,token in market['tokens'].items():self.tokens[token]={**market,'side':side}
            return copy.deepcopy(result)
        except Exception:
            with self.lock:
                result=copy.deepcopy(cached[1]) if cached else {'city':city,'targetDate':date,'markets':[],'source':'Gamma','receivedAt':None,'eventSlug':slug}
                result.update(stale=True,error='Gamma indisponível. Último catálogo preservado, se houver.');self.events[key]=(time.monotonic(),result)
                return result

    def register_position(self,p):
        token=p.get('token_id')
        if isinstance(token,str) and re.fullmatch(r'\d{1,100}',token):
            with self.lock:self.tokens.setdefault(token,{'id':p.get('market_id'),'conditionId':p.get('condition_id'),'side':p['side'],'city':p.get('city'),'targetDate':p.get('target_date'),'eventSlug':p.get('event_slug')})

    def book(self,token,force=False):
        if not isinstance(token,str):raise ValueError('Token inválido.')
        with self.lock:
            if token not in self.tokens:raise ValueError('Token não foi identificado no catálogo Gamma ou na carteira.')
            cached=self.books.get(token);meta=self.tokens[token]
            if cached and not force and time.monotonic()-cached[0]<10:return copy.deepcopy(cached[1])
        try:
            data=public_json(CLOB,'/book?'+urllib.parse.urlencode({'token_id':token}))
            if not isinstance(data,dict) or str(data.get('asset_id'))!=token:raise ValueError('Token divergente.')
            if meta.get('conditionId') and data.get('market')!=meta['conditionId']:raise ValueError('Mercado divergente.')
            bids=levels(data.get('bids'),True);asks=levels(data.get('asks'))
            result={'tokenId':token,'marketId':meta.get('id'),'side':meta.get('side'),'bids':bids,'asks':asks,
                    'bid':float(bids[0]['price']) if bids else None,'ask':float(asks[0]['price']) if asks else None,
                    'timestamp':iso_book(data.get('timestamp')),'receivedAt':now(),'source':'CLOB','stale':False,
                    'minSize':data.get('min_order_size'),'tickSize':data.get('tick_size'),'error':None}
            result['stale']=not fresh(result)
        except Exception:
            result=copy.deepcopy(cached[1]) if cached else {'tokenId':token,'marketId':meta.get('id'),'side':meta.get('side'),'bids':[],'asks':[],'bid':None,'ask':None,'timestamp':None,'receivedAt':None,'source':'CLOB'}
            result.update(stale=True,error='CLOB indisponível. Última cotação preservada; execução simulada bloqueada.')
        with self.lock:self.books[token]=(time.monotonic(),result)
        return copy.deepcopy(result)


    def discover(self,city,force=False):
        if not isinstance(city,str) or not re.fullmatch(r'[\w .-]{1,60}',city):raise ValueError('Cidade inválida.')
        with self.lock:
            cached=self.discoveries.get(city)
            if cached and not force and time.monotonic()-cached[0]<120:return copy.deepcopy(cached[1])
        try:
            found={};partial=False
            for page in (1,2):
                data=public_json(GAMMA,'/public-search?'+urllib.parse.urlencode({'q':'highest temperature in '+city,'limit_per_type':20,'page':page}))
                if not isinstance(data,dict) or not isinstance(data.get('events'),list):raise ValueError('Busca inválida.')
                for e in data['events']:
                    item=event_identity(e,city)
                    if item:found[item['slug']]=item
                more=data.get('pagination',{}).get('hasMore') is True
                if not more:break
                partial=page==2
            result={'city':city,'events':sorted(found.values(),key=lambda e:e['date'],reverse=True),'source':'Gamma',
                    'receivedAt':now(),'stale':False,'partial':partial,'error':None}
        except Exception:
            result=copy.deepcopy(cached[1]) if cached else {'city':city,'events':[],'source':'Gamma','receivedAt':None,'partial':True}
            result.update(stale=True,error='Busca Gamma indisponível. Nenhum vínculo aproximado foi criado.')
        with self.lock:self.discoveries[city]=(time.monotonic(),result)
        return copy.deepcopy(result)

    def detail(self,token,force=False):
        with self.lock:
            meta=copy.deepcopy(self.tokens.get(token))
            if not meta:raise ValueError('Token não verificado.')
            market_id=str(meta.get('id') or '')
            if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',market_id):raise ValueError('Mercado inválido.')
            cached=self.details.get(market_id)
        try:
            if cached and not force and time.monotonic()-cached[0]<30:result=copy.deepcopy(cached[1])
            else:
                raw=public_json(GAMMA,'/markets/'+urllib.parse.quote(market_id,safe=''))
                if not isinstance(raw,dict) or str(raw.get('id'))!=market_id:raise ValueError('ID Gamma divergente.')
                result=normalize_market(raw,{'slug':meta.get('eventSlug') or ''},meta.get('city'),meta.get('targetDate'))
                if not result:raise ValueError('Outcomes inválidos.')
                result.update(receivedAt=now(),stale=False,error=None)
            if not meta.get('conditionId') or result.get('conditionId')!=meta['conditionId'] or result.get('tokens',{}).get(meta.get('side'))!=token:raise ValueError('Condição ou outcome divergente.')
        except Exception:
            result=copy.deepcopy(cached[1]) if cached else {'id':market_id,'resolution':{'final':False,'status':'unknown'}}
            result.update(stale=True,error='Detalhes Gamma indisponíveis ou identidade divergente. Taxas/resultado não confirmados.',
                          feePolicy={'known':False,'reason':'Taxas Gamma não confirmadas.','source':'Gamma'})
        with self.lock:self.details[market_id]=(time.monotonic(),result)
        return copy.deepcopy(result)
