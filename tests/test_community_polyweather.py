"""Deterministic fixtures only; no external orders or network calls."""
import copy
from contextlib import closing
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
from polyweather import markets
from polyweather.server import Desk, Ledger


def stamp():return datetime.now(timezone.utc).isoformat()


def gamma():
    return [{'slug':'highest-temperature-in-miami-on-november-30-2026','title':'Highest temperature in Miami on November 30?',
        'markets':[{'id':'testmarket','conditionId':'testcondition','groupItemTitle':'84-85°F','outcomes':'["No","Yes"]',
        'clobTokenIds':'["900","901"]','positionIds':['101','102'],'version':'v2','outcomePrices':'["0.6","0.4"]',
        'feesEnabled':True,'feeSchedule':{'rate':.01,'exponent':1,'takerOnly':True},'active':True,'closed':False,'acceptingOrders':True,'enableOrderBook':True,'bestBid':.35,'bestAsk':.4}]}]


def book(token='102',bid='.35',ask='.4'):
    return {'asset_id':token,'market':'testcondition','timestamp':str(int(datetime.now(timezone.utc).timestamp()*1000)),
        'bids':[{'price':'.01','size':'1000'},{'price':bid,'size':'1000'}],
        'asks':[{'price':'.99','size':'1000'},{'price':ask,'size':'1000'}],'min_order_size':'5'}


def boundary(base,path):
    if base==markets.GAMMA:
        if path.startswith('/markets/'):return gamma()[0]['markets'][0]
        if path.startswith('/public-search'):return {'events':[],'pagination':{'hasMore':False}}
        return gamma()
    token=path.split('token_id=')[1];return book(token)


class MarketTests(unittest.TestCase):
    def setUp(self):self.feed=markets.MarketFeed()
    def test_outcomes_map_by_name_and_v2_uses_position_ids(self):
        m=markets.normalize_market(gamma()[0]['markets'][0],gamma()[0],'miami','2026-11-30')
        self.assertEqual(m['tokens'],{'YES':'102','NO':'101'});self.assertEqual(m['gammaPrices'],{'YES':.4,'NO':.6})
    @patch('polyweather.markets.public_json',side_effect=boundary)
    def test_exact_city_and_date_only(self,remote):
        result=self.feed.event('miami','2026-11-30');self.assertEqual(len(result['markets']),1)
        self.assertEqual(remote.call_args.args[1],'/events?slug=highest-temperature-in-miami-on-november-30-2026')
        different=self.feed.event('miami','2026-12-01');self.assertEqual(different['markets'],[])
    def test_unsorted_book(self):
        self.feed.tokens['102']={'id':'testmarket','conditionId':'testcondition','side':'YES'}
        with patch('polyweather.markets.public_json',return_value=book()):q=self.feed.book('102')
        self.assertEqual((q['bid'],q['ask']),(.35,.4));self.assertFalse(q['stale'])
    def test_unknown_token_is_not_fetched(self):
        with patch('polyweather.markets.public_json') as remote:
            with self.assertRaises(ValueError):self.feed.book('999')
        remote.assert_not_called()
    def test_mismatched_asset_and_condition_are_blocked(self):
        self.feed.tokens['102']={'id':'m','conditionId':'testcondition','side':'YES'}
        for data in [book('103'),{**book(),'market':'wrong'}]:
            with patch('polyweather.markets.public_json',return_value=data):q=self.feed.book('102',force=True)
            self.assertTrue(q['stale']);self.assertIsNone(q['bid'])
    def test_failure_preserves_last_quote_as_stale(self):
        self.feed.tokens['102']={'id':'m','conditionId':'testcondition','side':'YES'}
        with patch('polyweather.markets.public_json',return_value=book()):first=self.feed.book('102')
        with patch('polyweather.markets.public_json',side_effect=OSError('offline')):second=self.feed.book('102',force=True)
        self.assertEqual(first['timestamp'],second['timestamp']);self.assertEqual(second['bid'],.35);self.assertTrue(second['stale'])
        with self.assertRaises(ValueError):markets.vwap(second,'BUY',100)
    def test_depth_vwap(self):
        q={'timestamp':stamp(),'asks':[{'price':'.5','size':'50'},{'price':'.4','size':'50'}]}
        self.assertEqual(markets.vwap(q,'BUY',75),Decimal('32.5')/75)
        with self.assertRaises(ValueError):markets.vwap(q,'BUY',101)
    def test_old_or_future_book_cannot_fill(self):
        for delta in [-1000,1000]:
            q={'timestamp':(datetime.now(timezone.utc)+timedelta(seconds=delta)).isoformat(),'asks':[{'price':'.4','size':'1000'}]}
            with self.assertRaises(ValueError):markets.vwap(q,'BUY',100)
    def test_bad_numeric_levels_are_ignored(self):
        self.assertEqual(markets.levels([{'price':'NaN','size':'2'},{'price':'.5','size':'-3'},{'price':'.5','size':'2'}]),[{'price':'0.5','size':'2'}])


class MarketDeskTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.desk=Desk(self.tmp.name,autostart=False)
    def tearDown(self):self.tmp.cleanup()
    def purchase(self,**kwargs):
        return self.desk.post('/paper',{'action':'open_market','requestId':'purchase','city':'miami','targetDate':'2026-11-30',
            'marketId':'testmarket','side':'YES','qty':'100','maxPrice':'.4','feeBps':10,'confirmPaper':True,**kwargs})
    @patch('polyweather.markets.public_json',side_effect=boundary)
    def test_auto_pnl_buy_mark_close_and_idempotence(self,remote):
        s=self.purchase();p=s['positions'][0];self.assertEqual(p['token_id'],'102');self.assertEqual(s['pnl'],-5.24);self.assertEqual(p['markSource'],'CLOB')
        q={'bid':.5,'timestamp':stamp(),'stale':False};self.desk.ledger.mark_quotes({p['id']:q});self.assertEqual(self.desk.ledger.snapshot()['pnl'],9.76)
        with patch('polyweather.markets.public_json',side_effect=OSError('must not refetch duplicate')):self.purchase()
        self.assertEqual(len(self.desk.ledger.snapshot()['positions']),1)
        with patch('polyweather.markets.public_json',side_effect=lambda base,path:gamma()[0]['markets'][0] if base==markets.GAMMA else book(bid='.6',ask='.61')):
            s=self.desk.post('/paper',{'action':'close_market','requestId':'close','positionId':p['id'],'minPrice':'.6','feeBps':10,'confirmPaper':True})
        self.assertEqual(s['pnl'],19.52);self.assertEqual(s['realized'],19.52);self.assertEqual(s['positions'],[])
    @patch('polyweather.markets.public_json',side_effect=boundary)
    def test_no_is_own_book(self,remote):
        s=self.purchase(side='NO');self.assertEqual(s['positions'][0]['token_id'],'101');self.assertEqual(s['positions'][0]['entry'],.4)
    @patch('polyweather.markets.public_json',side_effect=boundary)
    def test_manual_mark_of_live_position_is_blocked(self,remote):
        p=self.purchase()['positions'][0]
        with self.assertRaises(ValueError):self.desk.post('/paper',{'action':'mark','requestId':'manual','positionId':p['id'],'price':1})
    @patch('polyweather.markets.public_json',side_effect=boundary)
    def test_limit_changed_and_closed_catalog_reject(self,remote):
        with self.assertRaises(ValueError):self.purchase(maxPrice='.39')
        self.assertEqual(self.desk.ledger.snapshot()['equity'],10000)
        closed=gamma();closed[0]['markets'][0]['closed']=True;self.desk.markets.events.clear()
        with patch('polyweather.markets.public_json',return_value=closed),self.assertRaises(ValueError):self.purchase()
    def test_browser_cannot_inject_quote_metadata(self):
        s=self.desk.post('/paper',{'action':'open','requestId':'manual','city':'miami','targetDate':'2026-11-30','bucket':'85°F','side':'YES','qty':100,'price':'.4','feeBps':0,'confirmPaper':True,'_initialMark':1,'_metadata':{'fake':True}})
        self.assertEqual(s['pnl'],0);self.assertEqual(s['positions'][0]['mark_source'],'manual');self.assertEqual(s['positions'][0]['token_id'],'')
    @patch('polyweather.markets.public_json',side_effect=boundary)
    def test_quote_failure_preserves_valuation_and_flags_stale(self,remote):
        p=self.purchase()['positions'][0];before=self.desk.ledger.snapshot()['equity'];self.desk.ledger.mark_quotes({p['id']:{'stale':True,'error':'offline'}})
        s=self.desk.ledger.snapshot();self.assertEqual(s['equity'],before);self.assertTrue(s['positions'][0]['quoteStale']);self.assertEqual(s['positions'][0]['quote_error'],'offline')
    def test_legacy_wallet_migration_preserves_cash(self):
        path=Path(self.tmp.name)/'legacy.sqlite'
        with closing(sqlite3.connect(path)) as c:
            c.executescript('CREATE TABLE wallet(id INTEGER PRIMARY KEY,cash INTEGER,initial INTEGER); INSERT INTO wallet VALUES(1,9876000000,10000000000); CREATE TABLE positions(id TEXT PRIMARY KEY,city TEXT,target_date TEXT,bucket TEXT,side TEXT,qty TEXT,entry TEXT,mark TEXT,fee INTEGER,cost INTEGER,opened TEXT,marked TEXT,status TEXT,realized INTEGER DEFAULT 0);')
        ledger=Ledger(path);self.assertEqual(ledger.snapshot()['cash'],9876)
        with ledger.connect() as c:self.assertIn('token_id',{r[1] for r in c.execute('PRAGMA table_info(positions)')})


if __name__=='__main__':unittest.main(verbosity=2)
