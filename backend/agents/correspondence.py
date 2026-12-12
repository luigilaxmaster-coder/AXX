"""Bounded, source-attributed analysis of messages supplied to CommunicationsEngine.

This module reads no mailbox, sends nothing and stores nothing. It distinguishes
extractive source text, heuristic classification and a supplied reply brief.
"""
import hashlib
import json
import re
from email.utils import parseaddr

from backend.agents.handoffs import inspect_and_sanitize_untrusted_text

MAX_MESSAGES = 100
MAX_MESSAGE_BYTES = 65536
MAX_BATCH_BYTES = 1024 * 1024
URGENT = ('urgente', 'urgent', 'asap', 'outage', 'deadline', 'hoy', 'vencimiento', 'bloquer', 'blocker')


def _text(value, field, *, limit=MAX_MESSAGE_BYTES):
    if value is None:
        return ''
    if not isinstance(value, str) or len(value.encode('utf-8')) > limit:
        raise ValueError(f'Invalid or oversized correspondence {field}')
    return value


def _safe(value):
    report = inspect_and_sanitize_untrusted_text(value)
    return report['sanitized_text'], bool(report['injection_detected'])


def analyze(messages, *, reply_brief=None):
    """Analyze supplied inbound/outbound messages without merging account scopes.

    References and explicit thread IDs establish grouping; a matching subject
    alone is insufficient. Summaries contain source extracts, not invented facts.
    A reviewable reply requires a brief; absent instructions remain explicit.
    """
    if not isinstance(messages, list) or len(messages) > MAX_MESSAGES:
        raise ValueError('Correspondence requires at most 100 messages')
    brief = _text(reply_brief, 'reply_brief', limit=16384)
    brief, brief_injection = _safe(brief)
    rows, total_bytes, seen = [], 0, {}
    parents = {}

    def root(key):
        parents.setdefault(key, key)
        while parents[key] != key:
            parents[key] = parents[parents[key]]
            key = parents[key]
        return key

    def union(a, b):
        a, b = root(a), root(b)
        if a != b:
            parents[max(a, b)] = min(a, b)

    for raw in messages:
        if not isinstance(raw, dict):
            raise ValueError('Correspondence message must be an object')
        body = _text(raw.get('body'), 'body')
        subject = _text(raw.get('subject'), 'subject', limit=1024)
        account = _text(raw.get('account_id') or 'provided-messages', 'account_id', limit=256)
        bounded = {}
        for field in ('id','body','subject','account_id','thread_id','folder','direction','source_ref','date','from','in_reply_to'):
            if field in raw:
                bounded[field] = _text(raw[field], field, limit=MAX_MESSAGE_BYTES if field=='body' else 1024)
        for field in ('references','to','cc'):
            value = raw.get(field)
            if value is None:
                continue
            if isinstance(value,str) and field!='references':
                bounded[field] = _text(value,field,limit=2048)
            elif isinstance(value,list) and len(value)<=32:
                bounded[field] = [_text(v,field,limit=256) for v in value]
            else:
                raise ValueError('Invalid correspondence address/reference list')
        digest = hashlib.sha256(json.dumps(bounded, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()
        mid = _text(raw.get('id') or 'provided-' + digest[:24], 'id', limit=256)
        key = (account, 'message', mid)
        total_bytes += len(body.encode('utf-8'))
        if total_bytes > MAX_BATCH_BYTES:
            raise ValueError('Correspondence batch exceeds 1 MiB')
        if key in seen:
            if seen[key] != digest:
                raise ValueError('Conflicting content for the same account/message identity')
            continue
        seen[key] = digest
        folder = _text(raw.get('folder') or 'inbox', 'folder', limit=64)
        direction = raw.get('direction') or ('outbound' if folder.casefold() in ('sent', 'sentitems', 'enviados') else 'inbound')
        if direction not in ('inbound', 'outbound'):
            raise ValueError('Correspondence direction must be inbound or outbound')
        clean, injection = _safe(body)
        clean_subject, subject_injection = _safe(subject)
        # Quoted history remains available as source, but is not presented as a
        # new request or a new source message in the thread summary.
        extracts = [line.strip() for line in clean.splitlines() if line.strip() and not line.lstrip().startswith('>')]
        signals = [word for word in URGENT if re.search(r'\b' + re.escape(word) + r'\b', '\n'.join(extracts).casefold())]
        request_signals = [word for word in ('puedes','podemos','confirma','revisa','please','could','can you')
                           if re.search(r'\b' + re.escape(word) + r'\b','\n'.join(extracts).casefold())]
        category = 'outgoing' if direction=='outbound' else (
            'action_request' if request_signals or any('?' in line for line in extracts) else 'information')
        summary = ' '.join(extracts)[:320]
        source = _text(raw.get('source_ref') or mid, 'source_ref', limit=512)
        sender, sender_injection = _safe(_text(raw.get('from') or 'unknown', 'from', limit=512))
        row = {'message_id':mid, 'account_id':account, 'from':sender, 'folder':folder, 'direction':direction,
               'received_at':_text(raw.get('date') or 'undetermined', 'date', limit=128),
               'subject':clean_subject, 'urgent':bool(signals), 'urgency_label_kind':'inference',
               'urgency_signals':signals, 'summary':summary, 'summary_kind':'source_extract',
               'category':category, 'category_kind':'heuristic_inference', 'request_signals':request_signals,
               'source_ref':source, 'source_sha256':digest,
               'source_hash_scope':'canonical_supplied_fields',
               'injection_sanitized':injection or subject_injection or sender_injection,
               'questions':[line[:512] for line in extracts if '?' in line][:8]}
        rows.append(row)
        root(key)
        thread = _text(raw.get('thread_id'), 'thread_id', limit=256)
        if thread:
            union(key, (account, 'thread', thread))
        references = raw.get('references') or []
        if not isinstance(references, list) or len(references) > 32:
            raise ValueError('Correspondence references must be a bounded list')
        references = [_text(v, 'reference', limit=256) for v in references]
        reply_to = _text(raw.get('in_reply_to'), 'in_reply_to', limit=256)
        for ref in references + ([reply_to] if reply_to else []):
            if ref:
                union(key, (account, 'message', ref))

    groups = {}
    for row in rows:
        groups.setdefault(root((row['account_id'],'message',row['message_id'])), []).append(row)
    threads = []
    for group, items in groups.items():
        inbound = [m for m in items if m['direction'] == 'inbound']
        last = inbound[-1] if inbound else items[-1]
        citations = [{'message_id':m['message_id'], 'source_ref':m['source_ref'], 'source_sha256':m['source_sha256']} for m in items]
        tid = 'thread-' + hashlib.sha256(json.dumps(group).encode()).hexdigest()[:24]
        display, _ = parseaddr(last['from'])
        display = re.sub(r'[\r\n<>]', '', display).strip()[:80]
        draft = None
        if inbound:
            # The address is only a review suggestion. It is never a recipient
            # authorization and is never passed to any sending tool.
            has_brief = bool(brief and not brief_injection)
            if has_brief:
                draft_body = f'Hola{(" " + display) if display else ""},\n\n{brief}\n'
                composition_kind = 'provided_reply_brief_with_source_context'
                brief_verification = 'unverified_proposal'
            else:
                # Produce a useful review artifact without inventing an answer or
                # sending private correspondence to an unapproved model route.
                question = last['questions'][0] if last['questions'] else None
                response_slot = (f'[Escribe aquí tu respuesta a: {question}]' if question
                                 else '[Escribe aquí una respuesta después de revisar el mensaje.]')
                draft_body = (f'Hola{(" " + display) if display else ""},\n\n'
                              f'Gracias por tu mensaje.\n\n{response_slot}\n')
                composition_kind = 'source_grounded_review_placeholder'
                brief_verification = 'not_provided' if not brief else 'rejected_untrusted_brief'
            draft = {'state':'review_required',
                     'subject':last['subject'] if re.match(r'(?i)^re:',last['subject']) else 'Re: ' + last['subject'],
                     'body':draft_body,
                     'reply_to_message_id':last['message_id'], 'citations':citations,
                     'composition_kind':composition_kind, 'requires_review':True,
                     'brief_verification':brief_verification,
                     'requires_approval_to_send':True, 'send_attempted':False}
        threads.append({'thread_id':tid, 'account_id':group[0], 'message_ids':[m['message_id'] for m in items],
                        'subject':last['subject'], 'incoming_count':len(inbound),
                        'outgoing_count':len(items)-len(inbound), 'summary_kind':'source_extracts',
                        'response_status':'awaiting_response' if items[-1]['direction']=='outbound' else 'needs_review',
                        'summary':[{'text':m['summary'],'message_id':m['message_id'],'source_ref':m['source_ref'],
                                    'source_sha256':m['source_sha256']} for m in items],
                        'questions':[{'text':q,'message_id':m['message_id']} for m in inbound for q in m['questions']],
                        'draft':draft, 'ordering':'supplied_order_dates_not_inferred'})
    return {'total':len(rows),'urgent_count':sum(m['urgent'] for m in rows), 'messages':rows, 'threads':threads,
            'input_scope':'provided_messages_only','mailbox_accessed':False,'send_attempted':False,
            'limitations':['Summaries and urgency/category labels are extractive or heuristic, not model-generated analysis.',
                           'Drafts with no approved brief use a source-grounded placeholder, not an answer; all drafts require review and addresses grant no sending authority.']}
