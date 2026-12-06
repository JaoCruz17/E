"""Gamma lifecycle regressions. All data synthetic; never sends external requests."""
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal
import copy
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
sys.path.insert(0,str(Path(__file__).resolve().parent))
from polyweather import markets
from polyweather.server import Desk, Ledger
from test_community_polyweather import gamma, book, boundary


def final_market(winner='YES'):
    m=copy.deepcopy(gamma()[0]['markets'][0]);m.update(closed=True,acceptingOrders=False,resolutionStatus='resolved',outcomePrices='["0.0","1.0"]' if winner=='YES' else '["1","0"]',updatedAt=datetime.now(timezone.utc).isoformat())
    return m


class FeeTests(unittest.TestCase):
    def quote(self,asks=None):return {'timestamp':datetime.now(timezone.utc).isoformat(),'asks':asks or [{'price':'.4','size':'1000'}]}
    def test_documented_weather_fee(self):
        policy=markets.fee_policy(gamma()[0]['markets'][0]);fill=markets.execution(self.quote(),'BUY',100,policy)
        self.assertEqual(fill['fee'],Decimal('.24'));self.assertEqual(fill['gross'],40)
    def test_depth_fee_is_not_fee_on_vwap(self):
        q=self.quote([{'price':'.5','size':'50'},{'price':'.4','size':'50'}]);fill=markets.execution(q,'BUY',75,markets.fee_policy(gamma()[0]['markets'][0]))
        self.assertEqual(fill['fee'],Decimal('.18250'));self.assertEqual(len(fill['detail']['fills']),2)
    def test_disabled_fee_is_explicit_zero(self):
        p=markets.fee_policy({'feesEnabled':False});self.assertTrue(p['known']);self.assertEqual(markets.execution(self.quote(),'BUY',100,p)['fee'],0)
    def test_missing_invalid_and_unsupported_fee_block(self):
        for m in [{},{'feesEnabled':True},{'feesEnabled':True,'feeSchedule':{'rate':.01,'exponent':2,'takerOnly':True}},{'feesEnabled':True,'feeSchedule':{'rate':'NaN','exponent':1,'takerOnly':True}}]:
            p=markets.fee_policy(m);self.assertFalse(p['known'])
            with self.assertRaises(ValueError):markets.execution(self.quote(),'BUY',100,p)
    def test_five_decimal_precision(self):
        fill=markets.execution(self.quote(),'BUY',Decimal('.001'),markets.fee_policy(gamma()[0]['markets'][0]));self.assertEqual(fill['fee'],Decimal('0'))
    def test_client_cannot_override_gamma_fee(self):
        with tempfile.TemporaryDirectory() as tmp,patch('polyweather.markets.public_json',side_effect=boundary):
            d=Desk(tmp,False);s=d.post('/paper',{'action':'open_market','requestId':'buy','city':'miami','targetDate':'2026-11-30','marketId':'testmarket','side':'YES','qty':100,'maxPrice':'.4','feeBps':0,'_officialFee':'0','confirmPaper':True})
            self.assertEqual(s['positions'][0]['fee'],.24);self.assertEqual(s['positions'][0]['fee_model'],'gamma')
            detail=json.loads(s['positions'][0]['entry_fee_detail']);self.assertEqual(detail['policy']['source'],'Gamma')
    def test_confirmed_debit_cap(self):
        with tempfile.TemporaryDirectory() as tmp,patch('polyweather.markets.public_json',side_effect=boundary):
            d=Desk(tmp,False)
            with self.assertRaises(ValueError):d.post('/paper',{'action':'open_market','requestId':'buy','city':'miami','targetDate':'2026-11-30','marketId':'testmarket','side':'YES','qty':100,'maxPrice':'.4','maxDebit':'40.10','confirmPaper':True})
            self.assertEqual(d.ledger.snapshot()['cash'],10000)


class ResolutionTests(unittest.TestCase):
    def test_final_vector_maps_by_name(self):
        e=markets.resolution_evidence(final_market());self.assertTrue(e['final']);self.assertEqual(e['payouts'],{'NO':'0','YES':'1'})
    def test_closed_and_prices_alone_are_not_final(self):
        m=final_market();m.pop('resolutionStatus');m['automaticallyResolved']=True;self.assertFalse(markets.resolution_evidence(m)['final'])
    def test_near_one_dispute_pending_and_void_block(self):
        for changes in [{'outcomePrices':'["0.001","0.999"]'},{'umaResolutionStatus':'disputed'},{'resolutionStatus':'proposed'},{'acceptingOrders':True},{'outcomePrices':'[".5",".5"]'},{'outcomePrices':'["NaN","1"]'}]:
            self.assertFalse(markets.resolution_evidence({**final_market(),**changes})['final'],changes)
    def test_legacy_explicit_uma_resolved(self):
        m=final_market();m.update(version='v1',resolutionStatus=None,umaResolutionStatus='resolved');self.assertTrue(markets.resolution_evidence(m)['final'])
    def test_legacy_history_last_state_must_be_resolved(self):
        m=final_market();m.update(version='v1',resolutionStatus=None,umaResolutionStatuses='["resolved","disputed"]');self.assertFalse(markets.resolution_evidence(m)['final'])


class SettlementTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.d=Desk(self.tmp.name,False)
        with patch('polyweather.markets.public_json',side_effect=boundary):
            self.s=self.d.post('/paper',{'action':'open_market','requestId':'buy','city':'miami','targetDate':'2026-11-30','marketId':'testmarket','side':'YES','qty':100,'maxPrice':'.4','confirmPaper':True})
        self.p=self.s['positions'][0]
    def tearDown(self):self.tmp.cleanup()
    def sync(self,m):
        with patch('polyweather.markets.public_json',return_value=m):self.d.sync_resolutions(force=True)
        return self.d.ledger.snapshot()
    def test_winner_credit_and_no_double_settlement_after_restart(self):
        s=self.sync(final_market());self.assertEqual(s['cash'],10059.76);self.assertEqual(s['realized'],59.76);self.assertEqual(s['positions'],[]);self.assertEqual(s['settlements'][0]['payout'],1)
        self.sync(final_market());self.assertEqual(self.d.ledger.snapshot()['cash'],10059.76)
        d=Desk(self.tmp.name,False)
        with patch('polyweather.markets.public_json',return_value=final_market()):d.sync_resolutions(force=True)
        self.assertEqual(d.ledger.snapshot()['cash'],10059.76);self.assertEqual(len(d.ledger.snapshot()['settlements']),1)
    def test_loser_receives_zero_not_last_bid(self):
        s=self.sync(final_market('NO'));self.assertEqual(s['cash'],9959.76);self.assertEqual(s['realized'],-40.24);self.assertEqual(s['settlements'][0]['credit'],0)
    def test_pending_result_preserves_open_position(self):
        m=final_market();m.update(resolutionStatus='proposed');s=self.sync(m);self.assertEqual(len(s['positions']),1);self.assertEqual(s['cash'],self.s['cash']);self.assertEqual(s['positions'][0]['settlement_state'],'proposed')
    def test_wrong_condition_or_outcome_never_credits(self):
        for changes in [{'conditionId':'wrong'},{'positionIds':['888','999']},{'id':'wrong'}]:
            s=self.sync({**final_market(),**changes});self.assertEqual(s['cash'],self.s['cash']);self.assertEqual(len(s['positions']),1)
    def test_gamma_outage_preserves_state(self):
        with patch('polyweather.markets.public_json',side_effect=OSError('offline')):self.d.sync_resolutions(force=True)
        s=self.d.ledger.snapshot();self.assertEqual(s['cash'],self.s['cash']);self.assertEqual(s['positions'][0]['settlement_state'],'unavailable')
    def test_no_outcome_and_yes_outcome_settle_together(self):
        with patch('polyweather.markets.public_json',side_effect=boundary):
            self.d.post('/paper',{'action':'open_market','requestId':'nobuy','city':'miami','targetDate':'2026-11-30','marketId':'testmarket','side':'NO','qty':100,'maxPrice':'.62','confirmPaper':True})
        s=self.sync(final_market('NO'));self.assertEqual(len(s['settlements']),2)
        self.assertEqual({r['side']:r['payout'] for r in s['settlements']},{'YES':0,'NO':1})
        self.assertEqual(s['cash'],10019.52)
    def test_settlement_and_close_cannot_double_credit(self):
        m=markets.normalize_market(final_market(),{'slug':'fixture'},'miami','2026-11-30')
        self.d.ledger.apply_resolutions({self.p['id']:m})
        with self.assertRaises(ValueError):self.d.post('/paper',{'action':'close_market','requestId':'lateclose','positionId':self.p['id'],'minPrice':'.1','confirmPaper':True})
        self.assertEqual(self.d.ledger.snapshot()['cash'],10059.76)
    def test_manual_position_never_settles(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Desk(tmp,False);d.post('/paper',{'action':'open','requestId':'m','city':'miami','targetDate':'2026-11-30','bucket':'85F','side':'YES','qty':100,'price':'.4','confirmPaper':True})
            with patch('polyweather.markets.public_json') as remote:d.sync_resolutions(force=True)
            remote.assert_not_called();self.assertEqual(len(d.ledger.snapshot()['positions']),1)
    def test_concurrent_reconciliation_credits_once(self):
        with patch('polyweather.markets.public_json',return_value=final_market()):
            threads=[threading.Thread(target=self.d.sync_resolutions,kwargs={'force':True}) for _ in range(3)]
            for t in threads:t.start()
            for t in threads:t.join()
        self.assertEqual(self.d.ledger.snapshot()['cash'],10059.76)


class DiscoveryTests(unittest.TestCase):
    def test_city_title_can_verify_noncanonical_slug(self):
        e={'slug':'highest-temperature-in-london-city-on-november-30-2026','title':'Highest temperature in London on November 30?'}
        self.assertEqual(markets.event_identity(e,'london')['date'],'2026-11-30')
    def test_wrong_city_lowest_and_bad_date_excluded(self):
        for slug in ['highest-temperature-in-paris-on-november-30-2026','lowest-temperature-in-london-on-november-30-2026','highest-temperature-in-london-on-february-31-2026']:
            self.assertIsNone(markets.event_identity({'slug':slug},'london'))
    def test_search_filters_and_paginates(self):
        feed=markets.MarketFeed();good={'slug':'highest-temperature-in-london-on-november-30-2026','title':'Highest temperature in London on November 30?'}
        calls=[]
        def remote(base,path):calls.append(path);return {'events':[good,{'slug':'highest-temperature-in-paris-on-november-30-2026'}],'pagination':{'hasMore':len(calls)==1}}
        with patch('polyweather.markets.public_json',side_effect=remote):result=feed.discover('london')
        self.assertEqual(len(result['events']),1);self.assertEqual(len(calls),2);self.assertFalse(result['partial'])
    def test_search_outage_marks_prior_results_stale(self):
        f=markets.MarketFeed();e={'slug':'highest-temperature-in-london-on-november-30-2026'}
        with patch('polyweather.markets.public_json',return_value={'events':[e]}):first=f.discover('london')
        with patch('polyweather.markets.public_json',side_effect=OSError('offline')):last=f.discover('london',True)
        self.assertEqual(first['events'],last['events']);self.assertTrue(last['stale'])
    def test_lookup_uses_verified_discovered_slug(self):
        f=markets.MarketFeed();e=copy.deepcopy(gamma()[0]);e['slug']='highest-temperature-in-miami-airport-on-november-30-2026'
        def remote(base,path):
            if path.startswith('/public-search'):return {'events':[e]}
            return [e] if 'miami-airport' in path else []
        with patch('polyweather.markets.public_json',side_effect=remote):result=f.event('miami','2026-11-30')
        self.assertEqual(result['eventSlug'],e['slug']);self.assertEqual(len(result['markets']),1)
    def test_ambiguous_results_do_not_autolink(self):
        f=markets.MarketFeed();e=copy.deepcopy(gamma()[0]);e['slug']='highest-temperature-in-miami-airport-on-november-30-2026';other={**e,'slug':'highest-temperature-in-miami-city-on-november-30-2026'}
        def remote(base,path):return {'events':[e,other]} if path.startswith('/public-search') else []
        with patch('polyweather.markets.public_json',side_effect=remote):result=f.event('miami','2026-11-30')
        self.assertEqual(result['markets'],[]);self.assertIn('ambiguidade',result['message'])


if __name__=='__main__':unittest.main(verbosity=2)
