"""Provided-message workflow; no real mailbox/provider/send acceptance claim."""
import copy
import json
import unittest
from unittest.mock import patch

from backend.agents.correspondence import analyze
from backend.tests import test_local_reminder_workflow as fixtures


class CorrespondenceTests(unittest.TestCase):
    def messages(self):
        return [
            {'id':'m1','account_id':'work','from':'Ana <ana@example.invalid>','subject':'Revisión de contrato',
             'body':'¿Podemos revisar la cláusula 4?\nLa versión enviada es v3.','folder':'inbox','date':'2026-12-11'},
            {'id':'m2','account_id':'work','from':'Luis <luis@example.invalid>','subject':'Re: Revisión de contrato',
             'body':'La versión v3 contiene el cambio de soporte.','folder':'sent','in_reply_to':'m1'},
            {'id':'m3','account_id':'personal','from':'Ana <ana@example.invalid>','subject':'Revisión de contrato',
             'body':'Una consulta diferente.','folder':'inbox'}]

    def test_received_sent_scope_thread_identity_citations_and_reviewable_reply(self):
        result=analyze(self.messages(),reply_brief='Puedo revisar la cláusula 4. Confirmaré los comentarios después de la revisión.')
        self.assertEqual(result['total'],3);self.assertEqual(len(result['threads']),2)
        thread=next(t for t in result['threads'] if t['account_id']=='work')
        self.assertEqual(thread['message_ids'],['m1','m2'])
        self.assertEqual((thread['incoming_count'],thread['outgoing_count']),(1,1))
        self.assertEqual(thread['response_status'],'awaiting_response')
        self.assertEqual([m['category'] for m in result['messages']],['action_request','outgoing','information'])
        self.assertIn('v3',thread['summary'][1]['text'])
        for summary in thread['summary']:
            source=next(m for m in result['messages'] if m['message_id']==summary['message_id'])
            self.assertEqual(summary['source_sha256'],source['source_sha256'])
        self.assertEqual(thread['questions'][0]['message_id'],'m1')
        draft=thread['draft'];self.assertEqual(draft['state'],'review_required')
        self.assertIn('cláusula 4',draft['body']);self.assertTrue(draft['requires_review'])
        self.assertFalse(draft['send_attempted']);self.assertFalse(result['mailbox_accessed'])

    def test_no_brief_is_not_a_finished_reply_and_outgoing_only_never_drafts_to_self(self):
        result=analyze(self.messages())
        self.assertTrue(all(t['draft']['state']=='needs_reply_brief' for t in result['threads']))
        self.assertTrue(all(t['draft']['body']=='' for t in result['threads']))
        outgoing=analyze([self.messages()[1]])
        self.assertIsNone(outgoing['threads'][0]['draft'])

    def test_subject_alone_cannot_merge_and_duplicate_identity_conflict_is_rejected(self):
        messages=self.messages();messages[2]['account_id']='work'
        self.assertEqual(len(analyze(messages)['threads']),2)
        self.assertEqual(analyze([messages[0],messages[0]])['total'],1)
        conflict=copy.deepcopy(messages[0]);conflict['body']='Otra versión del mensaje'
        with self.assertRaisesRegex(ValueError,'Conflicting'):
            analyze([messages[0],conflict])

    def test_reference_order_scope_and_thread_marker_collision(self):
        a,b,c=self.messages();c['id']='thread:abc';c['account_id']='work'
        a['thread_id']='abc'
        result=analyze([b,a,c])
        self.assertEqual(sorted(len(t['message_ids']) for t in result['threads']),[1,2])
        self.assertEqual({t['account_id'] for t in analyze(self.messages())['threads']},{'work','personal'})

    def test_quoted_urgency_is_not_new_request_and_limits_fail_closed(self):
        result=analyze([{'id':'one','body':'Gracias.\n> URGENTE: outage del gateway.'}])
        self.assertEqual(result['urgent_count'],0)
        self.assertNotIn('outage',result['messages'][0]['summary'])
        for bad in ([{}]*101,[{'body':'x'*65537}],[{'body':'ok','references':['x']*33}],['invalid']):
            with self.subTest(kind=type(bad[0]).__name__):
                with self.assertRaises(ValueError):analyze(bad)


class CorrespondenceConsumerTests(unittest.TestCase):
    setUp=fixtures.LocalReminderWorkflowTests.setUp
    tearDown=fixtures.LocalReminderWorkflowTests.tearDown
    _req=fixtures.LocalReminderWorkflowTests._req

    def test_authenticated_existing_route_and_chat_tool_preserve_scope_draft_and_no_effect(self):
        from backend.connect import chat_tools
        payload={'messages':CorrespondenceTests().messages(),
                 'reply_brief':'Revisaré la versión v3 antes de confirmar cambios.'}
        code,api=self._req('POST','/axx-api/agents/v1/nexus/maturity/inbox/triage',payload)
        self.assertEqual(code,200,api);self.assertEqual(len(api['threads']),2)
        _,tools=chat_tools.catalog(self.commands,
            {'providers':[{'name':'local','model':'fixture','enabled':True,'capabilities':['tools']}]},
            {'provider_name':'local','model':'fixture','selection_mode':'manual'},include_omnis=True)
        with patch.object(self.rt.nexus.maturity,'send_authorized_message',side_effect=AssertionError('analysis cannot send')):
            receipts=chat_tools.dispatch_batch(None,[{'id':'triage-call','type':'function','function':{
                'name':'axx_nexus_maturity_action','arguments':json.dumps({'capability':'triage_inbox','payload':payload})}}],
                tools,'correspondence-turn',{'conversation_id':self.cid},commands=self.commands,omnis_runtime=self.rt)
        self.assertEqual(receipts[0]['output'],api)
        self.assertEqual(self.executor.db.execute('SELECT COUNT(*) FROM operations').fetchone()[0],0)
        self.assertFalse(api['send_attempted'])


if __name__=='__main__':unittest.main()
