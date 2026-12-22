"""Actual EML snapshots via normal command approval, journal and readback."""
from email.message import EmailMessage
import hashlib
import json
import os
import subprocess
from pathlib import Path
import threading
import unittest
from unittest.mock import patch

from backend.actions.correspondence import decode,CorrespondenceTool
from backend.tests import test_commands_http as fixtures
from backend.tests import test_local_reminder_workflow as runtime_fixture


def write_email(root,name,mid,body,reply_to=None):
    root.mkdir(parents=True,exist_ok=True)
    msg=EmailMessage();msg['Message-ID']=mid;msg['From']='Ana <ana@example.invalid>'
    msg['To']='Luis <luis@example.invalid>';msg['Subject']='Revisión de contrato'
    if reply_to:msg['In-Reply-To']=reply_to
    msg.set_content(body)
    path=root/name;path.write_bytes(msg.as_bytes());return path


@unittest.skipUnless(os.name=='nt','Protected EML acquisition requires Windows handle identity')
class CorrespondenceAcquisitionTests(unittest.TestCase):
    setUp=fixtures.CommandsHttpTests.setUp
    tearDown=fixtures.CommandsHttpTests.tearDown
    start_runtime=fixtures.CommandsHttpTests.start_runtime
    request=fixtures.CommandsHttpTests.request

    def inputs(self):
        a=write_email(self.executor.workspace_root,'received.eml','<m1@example.invalid>',
                      '¿Podemos revisar la cláusula 4? La versión es v3.')
        b=write_email(self.executor.workspace_root,'sent.eml','<m2@example.invalid>',
                      'He enviado la versión v3.','<m1@example.invalid>')
        return {'files':[{'path':str(a),'direction':'inbound','account_id':'local-work'},
                         {'path':str(b),'direction':'outbound','account_id':'local-work'}],
                'reply_brief':'Revisaré la cláusula 4 antes de confirmar la versión.'}

    def test_real_command_approval_readback_threads_and_review_draft(self):
        inputs=self.inputs()
        code,prepared=self.request('commands/prepare',{'command_id':'axx.correspondence.analyze',
            'operation_id':'mail-review','inputs':inputs})
        self.assertEqual(code,200,prepared);self.assertTrue(prepared['requires_approval'])
        self.assertNotEqual(self.request('commands/execute',{'operation_id':'mail-review'})[0],200)
        code,result=self.request('commands/execute',{'operation_id':'mail-review','approved':True})
        self.assertEqual(code,200,result);self.assertEqual(result['state'],'succeeded',result)
        self.assertTrue(result['postconditions_passed'])
        out=result['output'];self.assertEqual(out['acquisition'],'approved_local_eml_snapshots')
        self.assertEqual(len(out['threads']),1)
        self.assertEqual((out['threads'][0]['incoming_count'],out['threads'][0]['outgoing_count']),(1,1))
        self.assertEqual(out['threads'][0]['draft']['state'],'review_required')
        for item in out['source_files']:
            self.assertEqual(hashlib.sha256(Path(item['path']).read_bytes()).hexdigest(),item['sha256'])
        self.assertFalse(out['mailbox_accessed']);self.assertFalse(out['send_attempted'])
        operation=self.executor.get_operation(result['action_operation_id'])
        self.assertEqual(operation['tool_name'],'correspondence_analyze')
        self.assertEqual(operation['state'],'succeeded')

    def test_source_change_before_independent_readback_rejects_without_repeat(self):
        inputs=self.inputs();source=Path(inputs['files'][0]['path'])
        self.commands.prepare('axx.correspondence.analyze',inputs,operation_id='mail-changing')
        original=CorrespondenceTool.verify_postconditions
        def changed(tool,params,result):
            source.write_bytes(source.read_bytes()+b'\nChanged after extraction\n')
            return original(tool,params,result)
        with patch.object(CorrespondenceTool,'verify_postconditions',changed):
            result=self.commands.execute('mail-changing',approved=True)
        self.assertEqual(result['state'],'failed',result)
        self.assertFalse(result['postconditions_passed'])
        action_id=result['action_operation_id']
        with patch.object(CorrespondenceTool,'execute_cancellable',side_effect=AssertionError('Failed read cannot automatically repeat')):
            replay=self.commands.execute('mail-changing',approved=True)
        self.assertEqual(replay['state'],'failed');self.assertEqual(replay['action_operation_id'],action_id)

    def test_opened_handle_escape_is_rejected_before_any_content_read(self):
        inputs=self.inputs()
        outside=write_email(Path(self.tmp.name),'swapped.eml','<outside>','Never read this synthetic body')
        real_open=Path.open
        reads=[]
        class Redirected:
            def __enter__(self):
                self.stream=real_open(outside,'rb');return self
            def __exit__(self,*args):self.stream.close()
            def fileno(self):return self.stream.fileno()
            def read(self,*args):reads.append(True);raise AssertionError('Must reject escaped handle before reading')
        with patch('pathlib.Path.open',return_value=Redirected()):
            result=CorrespondenceTool().execute_cancellable(inputs,self.executor.workspace_root,threading.Event())
        self.assertFalse(result.success);self.assertEqual(reads,[])

    def test_outside_workspace_is_rejected_before_open_and_mime_attachments_excluded(self):
        outside=write_email(Path(self.tmp.name),'outside.eml','<outside>','Private synthetic source')
        params={'files':[{'path':str(outside),'direction':'inbound','account_id':'outside'}]}
        tool=CorrespondenceTool()
        with patch('pathlib.Path.open',side_effect=AssertionError('Outside read forbidden')):
            result=tool.execute_cancellable(params,self.executor.workspace_root,threading.Event())
        self.assertFalse(result.success);self.assertIsNone(result.output)
        nested=EmailMessage();nested['Subject']='Attached source';nested.set_content('Attached secret must not be extracted')
        outer=EmailMessage();outer.set_content('Visible body.');outer.add_attachment(nested)
        snapshot={'sha256':hashlib.sha256(outer.as_bytes()).hexdigest()}
        item={'account_id':'local','direction':'inbound'}
        parsed=decode(outer.as_bytes(),item,snapshot)
        self.assertIn('Visible body',parsed['body']);self.assertNotIn('Attached secret',parsed['body'])
        html=EmailMessage();html.set_content('<p>Visible HTML.</p><script>bad()</script><img src="https://example.invalid/tracker">',subtype='html')
        parsed=decode(html.as_bytes(),item,snapshot)
        self.assertIn('Visible HTML',parsed['body']);self.assertNotIn('bad()',parsed['body'])
        self.assertNotIn('tracker',parsed['body'])


@unittest.skipUnless(os.name=='nt','Windows EML reader')
class CorrespondenceUIWorkflowTests(unittest.TestCase):
    setUpServer=runtime_fixture.LocalReminderWorkflowTests.setUp
    tearDown=runtime_fixture.LocalReminderWorkflowTests.tearDown

    def setUp(self):
        self.setUpServer()
        self.server.RequestHandlerClass=type('CorrespondenceUIHandler',(self.server.RequestHandlerClass,),
            {'commands':self.commands,'executor':self.executor})
        self.commands.channel_guard=self.server.commands_authorized

    def test_actual_ui_approval_edit_and_saved_document(self):
        files=[write_email(self.executor.workspace_root,'ui-received.eml','<ui-m1>',
                '¿Podemos revisar la cláusula 4? La versión es v3.'),
               write_email(self.executor.workspace_root,'ui-sent.eml','<ui-m2>',
                'He enviado la versión v3.','<ui-m1>')]
        env=dict(os.environ,AXX_TEST_REMINDER_ORIGIN=f'http://127.0.0.1:{self.port}',
            AXX_TEST_REMINDER_TOKEN=self.server.host_token,AXX_TEST_REMINDER_CID=self.cid,
            AXX_TEST_REMINDER_CONTEXT='reminder-connect',AXX_TEST_MAIL_FILES=json.dumps([str(p) for p in files]))
        for mode in ('correspondence-before','correspondence-test'):
            log=Path('build/nexus-gpt62/'+mode+'.log')
            with log.open('w',encoding='utf-8') as output:
                result=subprocess.run(['node','1.AXX/scripts/phase7-ui-harness.cjs',mode,
                    'build/nexus-gpt62/correspondence-visual'],env=env,stdout=output,stderr=subprocess.STDOUT,timeout=95)
            self.assertEqual(result.returncode,0,log.read_text(encoding='utf-8',errors='replace')[-1800:])
        docs=list(self.executor.workspace_root.glob('correo-*.md'))
        self.assertEqual(len(docs),1)
        text=docs[0].read_text(encoding='utf-8')
        self.assertIn('Este borrador fue editado antes de guardarse.',text)
        self.assertIn('eml:',text)
        rows=self.commands.db.execute('SELECT command_id,state FROM command_runs').fetchall()
        self.assertEqual(sorted((row[0],row[1]) for row in rows),
            [('axx.correspondence.analyze','succeeded'),('axx.document.create','succeeded')])


if __name__=='__main__':unittest.main()
