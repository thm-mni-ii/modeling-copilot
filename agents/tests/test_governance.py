"""Offline governance acceptance: real LangGraph execution with scripted model fixtures."""
import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'agents/src'))
os.environ['AGENTS_HOME']=str(ROOT/'agents')
os.environ.setdefault('LOCAL_MODEL','scripted-tests-only')
os.environ.setdefault('LOCAL_MODEL_BASE_URL','http://127.0.0.1:11434/v1')
from fastapi.testclient import TestClient
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import ValidationError
from modeling_agents.builder import build_agent
from modeling_agents.builder_ui import create_app
from modeling_agents.definitions import Definition, definition_document, definition_hash, load_definition
from modeling_agents.governance_validation import validate_governance
from modeling_agents.learner_memory import LearnerMemory
from modeling_agents.models import ModelSpec
from modeling_agents.tutor_context import TutorContext
from modeling_agents.tutor_demo import DemoSession
from modeling_agents.authoring import render_definition, parse_definition

SPEC=ModelSpec(id='local',provider='openai_compatible',context_window=32768,structured_output='provider')
TEXT='An entity is something we record information about, like a book. What details could describe a book?'
REPLY={'action':'explain_concept','tutor_reply':TEXT,'needs_more_context':False}
GOOD={'acceptable':True,'issues':[]}
class Scripted(FakeMessagesListChatModel):
    def bind_tools(self,tools,**kwargs):
        if tools and "response_format" in kwargs:
            raise ValueError("Endpoint does not support native JSON schema together with tools.")
        # Real providers answer a ToolStrategy schema with a tool call, not raw JSON.
        names=[getattr(tool,'name',None) if not isinstance(tool,dict) else tool.get('name',tool.get('function',{}).get('name')) for tool in tools]
        if 'TutorResponse' in names:
            converted=[]
            for message in self.responses:
                if message.tool_calls:
                    converted.append(message);continue
                try:
                    payload=json.loads(message.content)
                except (ValueError,TypeError):
                    # Intentionally malformed fixtures remain malformed.
                    converted.append(message);continue
                if isinstance(payload,dict) and 'action' in payload:
                    if 'student_message' in payload:
                        payload={**payload,'tutor_reply':payload['student_message']}
                        payload.pop('student_message')
                    converted.append(AIMessage(content='',tool_calls=[{'name':'TutorResponse','args':payload,'id':uuid4().hex}]))
                else:
                    converted.append(message)
            self.responses=converted
        return self.bind(**kwargs)
def model(*outputs):
    return Scripted(responses=[v if isinstance(v,AIMessage) else AIMessage(content=json.dumps(v)) for v in outputs])
class Recorder(BaseCallbackHandler):
    def __init__(self):self.prompts=[]
    def on_chat_model_start(self,serialized,messages,**kwargs):
        self.prompts.extend(m.text for batch in messages for m in batch if m.type=='system')

class GovernanceChecks(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.store=LearnerMemory(Path(self.temp.name)/'notes.sqlite')
        self.d=load_definition('governed-modeling-tutor')
    def runtime(self, main=None, specialist=None, d=None, owner='local:learner-a', checkpointer=None):
        d=d or self.d
        with patch('modeling_agents.builder.create_chat_model',return_value=(main or model(REPLY),SPEC)):
            agent=build_agent(d,checkpointer=checkpointer or InMemorySaver(),learner_id=owner,learner_memory=self.store)
        return DemoSession(d,agent,uuid4().hex)
    def resolve(self, special=None):
        return patch('modeling_agents.governance.create_chat_model',side_effect=lambda name:(special or model(GOOD),SPEC))
    def test_g01_definition_roundtrip_and_optional_compatibility(self):
        for fmt in ['json','yaml']:
            self.assertEqual(definition_hash(parse_definition(render_definition(self.d,fmt),fmt)),definition_hash(self.d))
        self.assertNotIn('subagents',definition_document(load_definition('baseline-assistant')))
    def test_g02_invalid_names_models_and_rules_rejected(self):
        for change in [{'policy':{'approval_required':['not_registered']}},{'subagents':[{'name':'bad','model':'missing','instructions':'x'}]}]:
            with self.assertRaises((ValueError,ValidationError)):
                validate_governance(Definition.model_validate({**definition_document(self.d),**change}))
        with self.assertRaises(ValidationError):
            Definition.model_validate({**definition_document(self.d),'memory':{'enabled':True,'approval_required':False}})
    def test_g03_memory_survives_reopen_and_is_scoped(self):
        self.store.add('A','modeling','entity','Needs a related example','student_report','s',90,'key')
        reopened=LearnerMemory(self.store.path)
        self.assertEqual(reopened.list('A','modeling')[0]['source'],'student_report')
        self.assertEqual(reopened.list('B','modeling'),[])
        self.assertEqual(reopened.list('A','sql'),[])
    def test_g04_memory_expiry_delete_and_idempotent_write(self):
        a=self.store.add('A','x','entity','Test','educator','s',1,'k')
        self.assertEqual(a,self.store.add('A','x','entity','Test','educator','s',1,'k'))
        self.assertFalse(self.store.delete('B','x',a))
        self.assertTrue(self.store.delete('A','x',a))
        self.store.add('A','x','entity','Old','student_report','s',1,'old')
        with self.store.connect() as db:db.execute('UPDATE notes SET expires=0')
        self.assertEqual(self.store.list('A','x'),[])
    def test_g05_no_learner_identity_fails_closed(self):
        with self.assertRaises(ValueError):self.runtime(owner=None)
    def test_g06_draft_is_withheld_until_approval(self):
        async def run():
            s=self.runtime()
            with self.resolve():await s._run('one','Help me begin.')
            self.assertEqual(s.run_state,'waiting_approval')
            self.assertFalse(any(e['type']=='message' for e in s.recorded_events))
            pending=(await s.agent.aget_state(s.config)).interrupts[0]
            # Reconstruct the agent over the same checkpointer: the paused graph resumes.
            with self.resolve():await s.resume_approval(pending.id,{'type':'approve'})
            replies=[e['data']['text'] for e in s.recorded_events if e['type']=='message']
            self.assertEqual(replies,[TEXT])
            with self.assertRaises(ValueError):await s.resume_approval(pending.id,{'type':'approve'})
        asyncio.run(run())
    @patch("modeling_agents.runtime.session.traceback.print_exc")
    def test_g07_edit_and_reject_do_not_leak_original(self, _expected_trace):
        async def run():
            for choice in ['edit','reject']:
                s=self.runtime()
                with self.resolve():await s._run('one','Help.')
                pending=(await s.agent.aget_state(s.config)).interrupts[0]
                with self.resolve():await s.resume_approval(pending.id,{'type':choice,'text':'What information would describe a library book?'})
                replies=[e['data']['text'] for e in s.recorded_events if e['type']=='message']
                self.assertEqual(replies,[] if choice=='reject' else ['What information would describe a library book?'])
        asyncio.run(run())
    def test_g08_bad_review_triggers_one_revision_then_holds(self):
        async def run():
            bad={'acceptable':False,'issues':['Reveals assignment elements.']}
            # Review -> repair -> review. Still unsafe, so it remains held even in guided auto mode.
            responses=iter([model(bad),model(REPLY),model(bad)])
            d=self.d.model_copy(deep=True);d.policy.approval_required=[]
            s=self.runtime(d=d)
            with patch('modeling_agents.governance.create_chat_model',side_effect=lambda name:(next(responses),SPEC)):
                await s._run('one','Help.')
            self.assertEqual(s.run_state,'waiting_approval')
            pending=(await s.agent.aget_state(s.config)).interrupts[0]
            self.assertFalse(pending.value['quality_review']['passed'])
            self.assertFalse(any(e['type']=='message' for e in s.recorded_events))
        asyncio.run(run())
    def test_g09_approved_historical_notes_reach_new_sessions(self):
        async def run():
            self.store.add('local:learner-a','modeling','entity','Earlier reported difficulty with this term.','student_report','old-session',90,'approved')
            for owner,expected in [('local:learner-a',True),('local:learner-b',False)]:
                s=self.runtime(owner=owner);recorder=Recorder();s.callbacks=[recorder]
                with self.resolve():await s._run('one','Help.')
                self.assertEqual(any('Earlier reported difficulty' in p for p in recorder.prompts),expected)
                notes=(await s.agent.aget_state(s.config)).values.get('learner_notes')
                self.assertEqual(bool(notes),expected)
        asyncio.run(run())
    def test_g10_advisor_is_an_actual_isolated_bounded_agent(self):
        async def run():
            calls=[AIMessage(content='',tool_calls=[{'name':'consult_teaching_advisor','args':{'query':'Suggest one unrelated example for an unfamiliar entity concept.'},'id':'consult-1'}]),AIMessage(content=json.dumps(REPLY))]
            s=self.runtime(main=Scripted(responses=calls))
            advisor=model(AIMessage(content='Use a library book as the unrelated example.'))
            responses=iter([advisor,model(GOOD)])
            with patch('modeling_agents.governance.create_chat_model',side_effect=lambda name:(next(responses),SPEC)):
                await s._run('one','Help.')
            self.assertTrue(any(e['type']=='tool_result' and e['data'].get('name')=='consult_teaching_advisor' for e in s.recorded_events))
            self.assertTrue(any(a['action']=='subagent_completed' for a in self.store.audit_list('local:learner-a','modeling')))
        asyncio.run(run())
    def test_g11_note_tool_cannot_write_before_approval_or_after_rejection(self):
        async def run():
            for decision in ['approve','reject']:
                call=AIMessage(content='',tool_calls=[{'name':'remember_learning','args':{'concept':'entity','observation':'Student requested a library example.'},'id':uuid4().hex}])
                s=self.runtime(main=model(call,REPLY),owner='local:'+decision)
                with self.resolve():await s._run('one','Help.')
                self.assertEqual(self.store.list('local:'+decision,'modeling'),[])
                pending=(await s.agent.aget_state(s.config)).interrupts[0]
                self.assertIn('action_requests',pending.value)
                with self.resolve():await s.resume_approval(pending.id,{'decisions':[{'type':decision}]})
                self.assertEqual(bool(self.store.list('local:'+decision,'modeling')),decision=='approve')
        asyncio.run(run())
    def test_g12_registered_tool_is_actually_gated(self):
        async def run():
            d=self.d.model_copy(deep=True);d.tools=['get_current_time'];d.policy.approval_required=['get_current_time']
            call=AIMessage(content='',tool_calls=[{'name':'get_current_time','args':{},'id':'clock'}])
            s=self.runtime(d=d,main=model(call,REPLY))
            with self.resolve():await s._run('one','Help.')
            self.assertFalse(any(e['type']=='tool_result' for e in s.recorded_events))
            p=(await s.agent.aget_state(s.config)).interrupts[0]
            with self.resolve():await s.resume_approval(p.id,{'decisions':[{'type':'reject'}]})
            toolresults=[e['data']['content'] for e in s.recorded_events if e['type']=='tool_result']
            self.assertTrue(toolresults);self.assertFalse(any('2026-' in str(t) for t in toolresults))
        asyncio.run(run())
    def test_g13_builder_note_controls_and_restart_readback(self):
        storage=Path(self.temp.name)/'definitions'
        note={'learner_id':'demo','namespace':'modeling','concept':'entity','observation':'Student requests a related example.','source':'student_report','approved':True}
        with TestClient(create_app(storage)) as c:
            self.assertEqual(c.post('/api/learner-notes',json={**note,'approved':False}).status_code,422)
            id=c.post('/api/learner-notes',json=note).json()['id']
            self.assertEqual(c.get('/api/learners/other/notes').json(),[])
        with TestClient(create_app(storage)) as c:
            self.assertEqual(c.get('/api/learners/demo/notes').json()[0]['id'],id)
            self.assertEqual(c.delete('/api/learners/other/notes/'+id).status_code,404)
            self.assertEqual(c.delete('/api/learners/demo/notes/'+id).status_code,200)
    def test_g14_builder_approval_flow_and_stale_decision_rejected(self):
        with TestClient(create_app(Path(self.temp.name)/'definitions')) as c:
            with patch('modeling_agents.builder.create_chat_model',return_value=(model(REPLY),SPEC)),self.resolve():
                r=c.post('/api/previews',json={'definition':definition_document(self.d),'learner_id':'demo','message':'Help.','context':{'assignment':'Model a supplied scenario.'}})
                self.assertEqual(r.status_code,202,r.text);id=r.json()['id']
                for _ in range(50):
                    import time
                    state=c.get('/api/previews/'+id).json()
                    if state['state'] not in ['queued','running']:break
                    time.sleep(.01)
                self.assertEqual(state['state'],'waiting_approval',state)
                self.assertFalse(any(e['type']=='message' for e in state['events']))
                pending=state['approvals'][0]
                request={'interrupt_id':pending['id'],'decision':{'type':'approve'}}
                self.assertEqual(c.post('/api/previews/'+id+'/approvals',json=request).status_code,202)
                for _ in range(50):
                    state=c.get('/api/previews/'+id).json()
                    if state['state'] not in ['queued','running']:break
                    time.sleep(.01)
                self.assertEqual(state['state'],'idle',state)
                self.assertEqual(len([e for e in state['events'] if e['type']=='message']),1)
                self.assertEqual(c.post('/api/previews/'+id+'/approvals',json=request).status_code,409)
    @patch("modeling_agents.runtime.session.traceback.print_exc")
    def test_g15_review_errors_fail_closed(self, _expected_trace):
        async def run():
            s=self.runtime()
            with patch('modeling_agents.governance.create_chat_model',side_effect=ValueError('Reviewer unavailable')):
                await s._run('one','Help.')
            self.assertFalse(any(e['type']=='message' for e in s.recorded_events))
            self.assertTrue(any(e['type']=='run_failed' for e in s.recorded_events))
        asyncio.run(run())

    @patch("modeling_agents.runtime.session.traceback.print_exc")
    def test_g16_previous_structured_reply_cannot_be_republished(self, _expected_trace):
        async def run():
            d=self.d.model_copy(deep=True);d.policy.approval_required=[]
            s=self.runtime(d=d,main=model(REPLY,AIMessage(content="No structured response")))
            with self.resolve():await s._run('one','Help.')
            before=len(s.recorded_events)
            with self.resolve():await s._run('two','Another question.')
            recent=s.recorded_events[before:]
            self.assertFalse(any(e['type']=='message' for e in recent))
            self.assertTrue(any(e['type']=='run_failed' for e in recent))
        asyncio.run(run())
    def test_g17_advisor_consultations_have_a_shared_turn_budget(self):
        async def run():
            calls=AIMessage(content='',tool_calls=[{'name':'consult_teaching_advisor','args':{'query':'Suggest a related example.'},'id':'advisor-'+str(i)} for i in [1,2]])
            s=self.runtime(main=model(calls,REPLY))
            responses=iter([model(AIMessage(content='Use a book.')),model(GOOD)])
            with patch('modeling_agents.governance.create_chat_model',side_effect=lambda name:(next(responses),SPEC)):
                await s._run('one','Help.')
            audit=self.store.audit_list('local:learner-a','modeling')
            self.assertEqual(len([a for a in audit if a['action']=='subagent_completed']),1)
            state=(await s.agent.aget_state(s.config)).values
            self.assertTrue(any('budget reached' in m.text for m in state['messages'] if m.type=='tool'))
        asyncio.run(run())
    def test_g18_checkpoint_can_resume_after_agent_reconstruction(self):
        async def run():
            cp=InMemorySaver();s=self.runtime(checkpointer=cp)
            with self.resolve():await s._run('one','Help.')
            pending=(await s.agent.aget_state(s.config)).interrupts[0]
            # Graph object recreated; this is not a process-restart durability test.
            replacement=self.runtime(checkpointer=cp)
            s.agent=replacement.agent
            with self.resolve():await s.resume_approval(pending.id,{'type':'approve'})
            self.assertEqual(len([e for e in s.recorded_events if e['type']=='message']),1)
        asyncio.run(run())
    def test_g19_learning_notes_are_readable_in_another_python_process(self):
        import subprocess
        self.store.add('A','modeling','entity','Needs a related example.','student_report','s',90,'key')
        env=dict(os.environ);env['PYTHONPATH']=str(ROOT/'agents/src')
        script="from pathlib import Path;from modeling_agents.learner_memory import LearnerMemory;import sys;print(LearnerMemory(Path(sys.argv[1])).list('A','modeling')[0]['concept'])"
        result=subprocess.run([sys.executable,'-c',script,str(self.store.path)],env=env,capture_output=True,text=True,check=True)
        self.assertEqual(result.stdout.strip(),'entity')
    def test_g20_wrong_interrupt_cannot_approve_a_draft(self):
        async def run():
            s=self.runtime()
            with self.resolve():await s._run('one','Help.')
            with self.assertRaises(ValueError):await s.resume_approval('another-session-id',{'type':'approve'})
            self.assertEqual(s.run_state,'waiting_approval')
            self.assertFalse(any(e['type']=='message' for e in s.recorded_events))
        asyncio.run(run())
    def test_g21_supervised_mode_gates_unlisted_main_tools(self):
        async def run():
            d=self.d.model_copy(deep=True);d.policy.autonomy='supervised';d.policy.approval_required=[];d.tools=['get_current_time']
            call=AIMessage(content='',tool_calls=[{'name':'get_current_time','args':{},'id':'clock'}])
            s=self.runtime(d=d,main=model(call,REPLY))
            with self.resolve():await s._run('one','Help.')
            pending=(await s.agent.aget_state(s.config)).interrupts[0]
            self.assertEqual(pending.value['action_requests'][0]['name'],'get_current_time')
            self.assertFalse(any(e['type']=='tool_result' for e in s.recorded_events))
        asyncio.run(run())
    def test_g22_no_unapproved_draft_or_advisor_text_in_public_events(self):
        async def run():
            s=self.runtime()
            with self.resolve():await s._run('one','Help.')
            self.assertNotIn(TEXT,json.dumps(s.recorded_events))
            self.assertTrue((await s.agent.aget_state(s.config)).interrupts)
        asyncio.run(run())
    def test_g23_edited_text_is_kept_for_the_next_turn(self):
        async def run():
            s=self.runtime()
            with self.resolve():await s._run('one','Help.')
            pending=(await s.agent.aget_state(s.config)).interrupts[0]
            edited='What details describe a library book?'
            with self.resolve():await s.resume_approval(pending.id,{'type':'edit','text':edited})
            state=(await s.agent.aget_state(s.config)).values
            self.assertIn(edited,state['messages'][-1].text)
        asyncio.run(run())

    def test_g24_mongo_adapter_indexes_scoped_idempotent_writes_and_expiry_filter(self):
        from unittest.mock import MagicMock
        from modeling_agents.mongo_learner_memory import MongoLearnerMemory, utc
        client=MagicMock();db=client.__getitem__.return_value
        notes=MagicMock();audit=MagicMock();db.__getitem__.side_effect=lambda name:notes if name=='learner_notes' else audit
        adapter=MongoLearnerMemory(client,'agents')
        self.assertTrue(any(c.kwargs.get('expireAfterSeconds')==0 for c in notes.create_index.call_args_list))
        notes.find_one.return_value={'id':'saved-note'}
        self.assertEqual(adapter.add('owner-A','modeling','entity','Needs an example.','tutor_observation','s',90,'approved-call'),'saved-note')
        query,update=notes.update_one.call_args.args
        self.assertEqual(query,{'owner':'owner-A','namespace':'modeling','approval_key':'approved-call'})
        self.assertEqual(update['$setOnInsert']['source'],'tutor_observation')
        self.assertTrue(notes.update_one.call_args.kwargs['upsert'])
        cursor=notes.find.return_value.sort.return_value.limit.return_value
        cursor.__iter__.return_value=iter([])
        self.assertEqual(adapter.list('owner-B','sql'),[])
        query=notes.find.call_args.args[0]
        self.assertEqual(query['owner'],'owner-B');self.assertEqual(query['namespace'],'sql');self.assertIn('$gt',query['expires'])
        adapter.delete('owner-A','modeling','saved-note')
        self.assertEqual(notes.delete_one.call_args.args[0],{'owner':'owner-A','namespace':'modeling','id':'saved-note'})
        adapter.close();client.close.assert_called_once()

    def test_g25_sqlite_handles_close_after_every_operation_and_error(self):
        import sqlite3
        connect=sqlite3.connect
        handles=[]
        def tracked(*args,**kwargs):
            db=connect(*args,**kwargs);handles.append(db);return db
        with patch('modeling_agents.learner_memory.sqlite3.connect',side_effect=tracked):
            store=LearnerMemory(Path(self.temp.name)/'closure-check.sqlite')
            id=store.add('A','modeling','entity','Needs an example.','student_report','s',90,'key')
            store.list('A','modeling')
            store.audit('A','modeling','check',{})
            store.audit_list('A','modeling')
            store.delete('A','modeling',id)
            with self.assertRaises(RuntimeError):
                with store.connect() as db:
                    db.execute('INSERT INTO audit VALUES(?,?,?,?,?,?)',('rollback','A','modeling','x','{}',0))
                    raise RuntimeError('Force transaction rollback and handle cleanup.')
            with store.connect() as db:
                self.assertIsNone(db.execute("SELECT id FROM audit WHERE id='rollback'").fetchone())
        self.assertGreaterEqual(len(handles),8)
        for db in handles:
            with self.assertRaises(sqlite3.ProgrammingError):
                db.execute('SELECT 1')
        # Do not rely on garbage collection to release files before deletion.
        (Path(self.temp.name)/'closure-check.sqlite').unlink()

    def test_g26_tool_enabled_tutor_uses_response_tool_not_native_json(self):
        async def run():
            s=self.runtime()
            with self.resolve():await s._run('one','Help.')
            state=(await s.agent.aget_state(s.config)).values
            calls=[call for m in state['messages'] if m.type=='ai' for call in m.tool_calls]
            self.assertTrue(any(call['name']=='TutorResponse' for call in calls))
            self.assertEqual(s.run_state,'waiting_approval')
            self.assertFalse(any(e['type']=='message' for e in s.recorded_events))
        asyncio.run(run())

    def test_g27_openai_transport_never_sends_json_format_with_runtime_tools(self):
        import httpx
        from langchain_openai import ChatOpenAI
        requests=[]
        def handler(request):
            body=json.loads(request.content);requests.append(body)
            if body.get('tools') and body.get('response_format'):
                return httpx.Response(400,json={'error':{'message':'Cannot use response_format or json_schema with tools.','type':'invalid_request_error'}})
            chunks=[{'id':'chat-fixture','object':'chat.completion.chunk','created':0,'model':'fixture','choices':[{'index':0,'delta':{'role':'assistant','tool_calls':[{'index':0,'id':'response-fixture','type':'function','function':{'name':'TutorResponse','arguments':json.dumps(REPLY)}}]},'finish_reason':None}]},
                    {'id':'chat-fixture','object':'chat.completion.chunk','created':0,'model':'fixture','choices':[{'index':0,'delta':{},'finish_reason':'tool_calls'}]}]
            content=''.join('data: '+json.dumps(chunk)+'\n\n' for chunk in chunks)+'data: [DONE]\n\n'
            return httpx.Response(200,headers={'content-type':'text/event-stream'},content=content)
        async def run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                real_client_model=ChatOpenAI(model='fixture',base_url='http://transport-fixture/v1',api_key='fixture',http_async_client=client)
                s=self.runtime(main=real_client_model)
                with self.resolve():await s._run('one','Help.')
                self.assertEqual(s.run_state,'waiting_approval',s.recorded_events)
                self.assertTrue(requests)
                self.assertTrue(requests[0]['tools'])
                self.assertNotIn('response_format',requests[0])
                self.assertIn('TutorResponse',[tool['function']['name'] for tool in requests[0]['tools']])
        asyncio.run(run())

    def test_g28_plain_text_tutor_draft_is_formatted_before_review_and_approval(self):
        async def run():
            s=self.runtime(main=model(AIMessage(content=TEXT)))
            outputs=iter([model(REPLY),model(GOOD)])
            with patch('modeling_agents.governance.create_chat_model',side_effect=lambda name:(next(outputs),SPEC)):
                await s._run('one','Help.')
            self.assertEqual(s.run_state,'waiting_approval',s.recorded_events)
            self.assertFalse(any(e['type']=='message' for e in s.recorded_events))
            pending=(await s.agent.aget_state(s.config)).interrupts[0]
            self.assertEqual(pending.value['draft']['tutor_reply'],TEXT)
            await s.resume_approval(pending.id,{'type':'approve'})
            self.assertEqual([e['data']['text'] for e in s.recorded_events if e['type']=='message'],[TEXT])
            self.assertTrue(any(a['action']=='draft_formatted' for a in self.store.audit_list('local:learner-a','modeling')))
        asyncio.run(run())
    @patch('modeling_agents.runtime.session.traceback.print_exc')
    def test_g29_empty_response_does_not_format_or_reuse_an_old_draft(self,_log):
        async def run():
            s=self.runtime(main=model(REPLY,AIMessage(content='')))
            with self.resolve():await s._run('one','Help.')
            pending=(await s.agent.aget_state(s.config)).interrupts[0]
            await s.resume_approval(pending.id,{'type':'approve'})
            before=len(s.recorded_events)
            with patch('modeling_agents.governance.create_chat_model') as factory:
                await s._run('two','Another question.')
            factory.assert_not_called()
            self.assertFalse(any(e['type']=='message' for e in s.recorded_events[before:]))
            self.assertTrue(any(e['type']=='run_failed' for e in s.recorded_events[before:]))
        asyncio.run(run())

    def test_g30_plain_text_transport_then_tool_free_json_transport(self):
        import httpx
        from langchain_openai import ChatOpenAI
        requests=[]
        def handler(request):
            body=json.loads(request.content);requests.append(body)
            if body.get('tools') and body.get('response_format'):
                return httpx.Response(400,json={'error':{'message':'Cannot combine JSON format and tools.','type':'invalid_request_error'}})
            if body.get('stream'):
                chunks=[{'id':'plain-fixture','object':'chat.completion.chunk','created':0,'model':'fixture','choices':[{'index':0,'delta':{'role':'assistant','content':json.dumps(REPLY) if body.get('response_format') else TEXT},'finish_reason':None}]},
                        {'id':'plain-fixture','object':'chat.completion.chunk','created':0,'model':'fixture','choices':[{'index':0,'delta':{},'finish_reason':'stop'}]}]
                content=''.join('data: '+json.dumps(chunk)+'\n\n' for chunk in chunks)+'data: [DONE]\n\n'
                return httpx.Response(200,headers={'content-type':'text/event-stream'},content=content)
            return httpx.Response(200,json={'id':'format-fixture','object':'chat.completion','created':0,'model':'fixture','choices':[{'index':0,'message':{'role':'assistant','content':json.dumps(REPLY)},'finish_reason':'stop'}],'usage':{'prompt_tokens':10,'completion_tokens':20,'total_tokens':30}})
        async def run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                actual=ChatOpenAI(model='fixture',base_url='http://transport-fixture/v1',api_key='fixture',http_async_client=client)
                s=self.runtime(main=actual)
                outputs=iter([(actual,SPEC),(model(GOOD),SPEC)])
                with patch('modeling_agents.governance.create_chat_model',side_effect=lambda name:next(outputs)):
                    await s._run('one','Help.')
                self.assertEqual(s.run_state,'waiting_approval',s.recorded_events)
                self.assertEqual(len(requests),2)
                self.assertTrue(requests[0]['tools']);self.assertNotIn('response_format',requests[0])
                self.assertFalse(requests[1].get('tools'));self.assertIn('response_format',requests[1])
                self.assertFalse(any(e['type']=='message' for e in s.recorded_events))
        asyncio.run(run())

if __name__=='__main__':unittest.main(verbosity=2)
