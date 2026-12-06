"""Offline teamwork tests. All completions and credentials are fictitious."""
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import urllib.error

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import community_team as team


class TeamTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.env=patch.dict(os.environ,{'VO_OPENCODE_CONFIG_DIR':str(self.root/'private/config')})
        self.env.start()
        (self.root/'private/config').mkdir(parents=True)
        (self.root/'private/config/opencode.json').write_text(json.dumps({'model':'openrouter/fake/default'}))
        (self.root/'private/openrouter.key').write_text('dummy-team-key')
        self.agents=[{'profile':'planner','name':'Planejador','role':'Planejar','model':'',
                      'instructions':'Separe o trabalho em etapas.'},
                     {'profile':'reviewer','name':'Revisor','role':'Revisar','model':'openrouter/fake/reviewer',
                      'instructions':'Aponte riscos.'}]
        self.listing=patch.object(team.community_agents,'listing',return_value={'available':True,'agents':self.agents})
        self.listing.start()
        self.manager=team.TeamManager()
        self.body={'requestId':'a'*32,'task':'Planeje uma loja.','profiles':['planner','reviewer'],
                   'maxTokens':512,'confirmCosts':True}

    def tearDown(self):
        if self.manager.active:
            self.manager.active['cancel'].set()
            self.wait()
        self.listing.stop();self.env.stop();self.tmp.cleanup()

    def wait(self):
        limit=time.monotonic()+5
        while self.manager.active and not self.manager.active.get('storageFailed') and time.monotonic()<limit:
            time.sleep(.01)
        self.assertTrue(not self.manager.active or self.manager.active.get('storageFailed'))
        return self.manager.view(self.root,self.body['requestId'])[0].get('run')

    def test_order_shared_context_synthesis_and_private_history(self):
        sent=[]
        def complete(key,model,messages,max_tokens):
            sent.append((key,model,messages,max_tokens))
            return {'text':f'Resposta {len(sent)}','truncated':False,'usage':{'total_tokens':12}}
        with patch.object(team,'_complete',side_effect=complete):
            result,code=self.manager.start({},self.root,self.body)
            self.assertEqual(code,202,result)
            row=self.wait()
        self.assertEqual(len(sent),3)
        self.assertEqual([s[1] for s in sent],['openrouter/fake/default','openrouter/fake/reviewer','openrouter/fake/default'])
        self.assertTrue(all(s[3]==512 for s in sent))
        payload=json.loads(sent[1][2][1]['content'])
        self.assertEqual(payload['previousContributions'][0]['text'],'Resposta 1')
        self.assertEqual(len(json.loads(sent[2][2][1]['content'])['previousContributions']),2)
        self.assertIn('Separe o trabalho',sent[0][2][0]['content'])
        self.assertEqual(row['final'],'Resposta 3')
        self.assertEqual(row['status'],'completed')
        self.assertEqual(row['callsSent'],3)
        raw=(self.root/'community-team'/('a'*32+'.json')).read_text()
        self.assertNotIn('dummy-team-key',raw)
        self.assertNotIn('Separe o trabalho',raw)
        self.assertEqual((self.root/'community-team'/('a'*32+'.json')).stat().st_mode&0o777,0o600)
        # Same request ID cannot create paid calls again, even on a new manager.
        with patch.object(team,'_complete') as call:
            self.assertEqual(team.TeamManager().start({},self.root,self.body)[1],200)
            call.assert_not_called()

    def test_no_network_for_invalid_input(self):
        invalid=[{'task':''},{'confirmCosts':False},{'profiles':['planner']},
                 {'profiles':['planner','planner']},{'profiles':['planner','missing']},
                 {'requestId':'../../escape'},{'maxTokens':True},{'maxTokens':2049},
                 {'task':'x'*6001},{'profiles':['planner','reviewer','third','fourth','fifth']}]
        with patch.object(team,'_complete') as call:
            for change in invalid:
                with self.subTest(change=change):
                    result,code=self.manager.start({},self.root,{**self.body,**change})
                    self.assertEqual(code,400,result)
            call.assert_not_called()

    def test_missing_key_and_invalid_model_never_start(self):
        path=self.root/'private/openrouter.key';path.unlink()
        with patch.object(team,'_complete') as call:
            self.assertEqual(self.manager.start({},self.root,self.body)[1],400)
            path.write_text('dummy-team-key')
            self.agents[1]['model']='https://untrusted.example'
            self.assertEqual(self.manager.start({},self.root,self.body)[1],400)
            call.assert_not_called()

    def test_stop_prevents_later_calls_and_only_one_active_run(self):
        entered=threading.Event();release=threading.Event();sent=[]
        def complete(*args):
            sent.append(args);entered.set();release.wait(3)
            return {'text':'Contribuição preservada','truncated':False,'usage':{}}
        with patch.object(team,'_complete',side_effect=complete):
            self.manager.start({},self.root,self.body)
            self.assertTrue(entered.wait(2))
            self.assertEqual(self.manager.start({},self.root,self.body)[1],200)
            self.assertEqual(self.manager.start({},self.root,{**self.body,'requestId':'b'*32})[1],409)
            result,code=self.manager.cancel(self.root,{'id':'a'*32})
            self.assertEqual(code,200)
            self.assertEqual(result['run']['status'],'cancelling')
            release.set();row=self.wait()
        self.assertEqual(len(sent),1)
        self.assertEqual(row['status'],'cancelled')
        self.assertEqual(row['final'],'')
        self.assertEqual(row['steps'][0]['text'],'Contribuição preservada')
        self.assertTrue(all(s['status']=='skipped' for s in row['steps'][1:]))

    def test_failure_no_retry_and_redaction(self):
        def complete(*args):
            raise team.TeamError('Erro dummy-team-key')
        with patch.object(team,'_complete',side_effect=complete) as call:
            self.manager.start({},self.root,self.body);row=self.wait()
        self.assertEqual(call.call_count,1)
        self.assertEqual(row['status'],'failed')
        self.assertNotIn('dummy-team-key',json.dumps(row))
        self.assertEqual(row['steps'][1]['status'],'skipped')

    def test_restart_never_replays_a_running_job(self):
        folder=self.root/'community-team';folder.mkdir()
        row={'id':'a'*32,'status':'running','task':'Interrompida','createdAt':1,
             'steps':[{'status':'running'}]}
        (folder/('a'*32+'.json')).write_text(json.dumps(row))
        with patch.object(team,'_complete') as call:
            result,code=self.manager.view(self.root,'a'*32)
            self.assertEqual(code,200)
            self.assertEqual(result['run']['status'],'interrupted')
            self.assertEqual(result['run']['steps'][0]['status'],'interrupted')
            self.manager.start({},self.root,self.body)
            call.assert_not_called()

    def test_write_failure_prevents_paid_call(self):
        original=self.manager._write;count=0
        def write(folder,row):
            nonlocal count
            count+=1
            if count==2:raise OSError('disk full')
            return original(folder,row)
        with patch.object(self.manager,'_write',side_effect=write),patch.object(team,'_complete') as call:
            self.manager.start({},self.root,self.body);row=self.wait()
        call.assert_not_called()
        self.assertEqual(row['status'],'failed')

    def test_history_retention(self):
        folder=self.root/'community-team';folder.mkdir()
        for n in range(23):
            rid=f'{n:032x}'
            (folder/(rid+'.json')).write_text(json.dumps({'id':rid,'status':'completed','task':'Old','createdAt':n}))
        with patch.object(team,'_complete',return_value={'text':'OK','truncated':False,'usage':{}}):
            self.manager.start({},self.root,self.body);self.wait()
        self.assertEqual(len(list(folder.glob('*.json'))),20)
        self.assertEqual(len(self.manager.view(self.root)[0]['runs']),20)

    def test_fixed_api_payload_limits_and_no_tools(self):
        class Response:
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def read(self,limit):
                self.limit=limit
                return json.dumps({'choices':[{'message':{'content':'x'*8100},'finish_reason':'length'}],
                                   'usage':{'total_tokens':30,'cost':'secret','prompt_tokens':-1}}).encode()
        class Opener:
            def open(self,req,timeout):
                self.req,self.timeout=req,timeout
                return Response()
        opener=Opener()
        with patch.object(team.urllib.request,'build_opener',return_value=opener):
            out=team._complete('dummy-team-key','openrouter/fake/model',[{'role':'user','content':'Olá'}],768)
        self.assertEqual(opener.req.full_url,'https://openrouter.ai/api/v1/chat/completions')
        body=json.loads(opener.req.data)
        self.assertEqual(body['max_tokens'],768)
        self.assertNotIn('tools',body)
        self.assertNotIn('dummy-team-key',opener.req.full_url)
        self.assertEqual(len(out['text']),8000)
        self.assertTrue(out['truncated'])
        self.assertEqual(out['usage'],{'total_tokens':30})
        self.assertIsNone(team._NoRedirect().redirect_request(None,None,302,'',{},'https://evil.example'))

    def test_four_participants_are_exactly_five_calls(self):
        self.agents.extend([
            {'profile':'writer','name':'Writer','role':'Write','model':'','instructions':''},
            {'profile':'critic','name':'Critic','role':'Critic','model':'','instructions':''}])
        self.body['profiles']=['planner','reviewer','writer','critic']
        with patch.object(team,'_complete',return_value={'text':'Limited result','truncated':True,'usage':{}}) as call:
            self.manager.start({},self.root,self.body);row=self.wait()
        self.assertEqual(call.call_count,5)
        self.assertEqual(len(row['steps']),5)
        self.assertTrue(all(s['truncated'] for s in row['steps']))
        self.assertEqual(row['status'],'completed')

    def test_invalid_status_and_cancellation_ids(self):
        for bad in ('../../escape', '', 12):
            self.assertEqual(self.manager.view(self.root,bad)[1],400)
            self.assertEqual(self.manager.cancel(self.root,{'id':bad})[1],400)
        self.assertEqual(self.manager.view(self.root,'f'*32)[1],404)

    def test_failed_terminal_snapshot_cannot_be_changed_by_stop(self):
        folder=self.root/'community-team'
        self.manager.active={'folder':folder,'cancel':threading.Event(),
            'row':{'id':'a'*32,'status':'failed'},'storageFailed':True}
        result,code=self.manager.cancel(self.root,{'id':'a'*32})
        self.assertEqual(code,200)
        self.assertEqual(result['run']['status'],'failed')
        self.manager.active=None

    def test_upstream_error_body_is_not_exposed(self):
        with patch.object(team.urllib.request,'build_opener') as build:
            build.return_value.open.side_effect=urllib.error.HTTPError('https://fixed',401,'dummy-team-key',{},None)
            with self.assertRaises(team.TeamError) as raised:
                team._complete('dummy-team-key','openrouter/fake/model',[],512)
        self.assertNotIn('dummy-team-key',str(raised.exception))
        self.assertIn('Chave recusada',str(raised.exception))


if __name__=='__main__':
    unittest.main()
