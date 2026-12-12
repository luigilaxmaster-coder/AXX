"""Approved Knowledge Fabric entity upsert in the shared Nexus database."""
from __future__ import annotations

import json
import math
import time


def validate(inputs):
    allowed = {'entity_id', 'kind', 'canonical_name', 'aliases', 'scope', 'source_ref', 'attributes', 'confidence'}
    if not isinstance(inputs, dict) or set(inputs) - allowed:
        raise ValueError('Invalid knowledge entity inputs')
    for key, maximum in (('entity_id', 160), ('kind', 80), ('canonical_name', 240), ('source_ref', 1024)):
        value = inputs.get(key)
        if not isinstance(value, str) or not value.strip() or len(value) > maximum or '\x00' in value:
            raise ValueError(f'Invalid {key}')
    if 'scope' in inputs and (not isinstance(inputs['scope'], str) or not inputs['scope'].strip()
                              or len(inputs['scope']) > 80 or '\x00' in inputs['scope']):
        raise ValueError('Invalid scope')
    aliases = inputs.get('aliases', [])
    attributes = inputs.get('attributes', {})
    if not isinstance(aliases, list) or len(aliases) > 32 or not all(
            isinstance(x, str) and 0 < len(x) <= 200 and '\x00' not in x for x in aliases):
        raise ValueError('Invalid entity aliases')
    if not isinstance(attributes, dict) or len(attributes) > 64:
        raise ValueError('Invalid entity attributes')
    if len(json.dumps(attributes, sort_keys=True, ensure_ascii=False, allow_nan=False).encode('utf-8')) > 16384:
        raise ValueError('Entity attributes exceed the supported size')
    confidence = inputs.get('confidence', 1.0)
    if type(confidence) not in (int, float) or not math.isfinite(confidence) or not 0 <= confidence <= 1:
        raise ValueError('Invalid entity confidence')


class KnowledgeEntityTool:
    name = 'knowledge_entity_upsert'
    version = '1.0.0'
    description = 'Upsert one provenance-attributed Knowledge Fabric entity with explicit approval and shared-journal readback.'

    def verify_preconditions(self, inputs):
        try:
            validate(inputs)
            return True, 'Bounded Knowledge Fabric entity'
        except (ValueError, TypeError):
            return False, 'Invalid Knowledge Fabric entity'

    def execute(self, inputs):
        from .tools import ToolResult
        return ToolResult(False, error='Knowledge entity mutation requires the shared ActionExecutor journal')

    def execute_cancellable(self, inputs, workspace_root, cancelled):
        return self.execute(inputs)

    def execute_admitted(self, inputs, workspace_root, cancelled, executor, operation_id):
        from .tools import ToolResult
        try:
            validate(inputs)
            if cancelled.is_set():
                raise ValueError('Entity upsert cancelled before admission')
            aliases = json.dumps(inputs.get('aliases', []), ensure_ascii=False, separators=(',', ':'))
            attributes = json.dumps(inputs.get('attributes', {}), sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
            confidence = float(inputs.get('confidence', 1.0))
            with executor.lock, executor.db:
                table = executor.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='nexus_knowledge_entities'").fetchone()
                if not table:
                    raise RuntimeError('Shared Nexus knowledge entity schema unavailable')
                executor.db.execute('''INSERT INTO nexus_knowledge_entities
                    (entity_id,kind,canonical_name,aliases_json,scope,source_ref,attributes_json,confidence,updated_at)
                    VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(entity_id) DO UPDATE SET
                    kind=excluded.kind,canonical_name=excluded.canonical_name,aliases_json=excluded.aliases_json,
                    scope=excluded.scope,source_ref=excluded.source_ref,attributes_json=excluded.attributes_json,
                    confidence=excluded.confidence,updated_at=excluded.updated_at''',
                    (inputs['entity_id'], inputs['kind'], inputs['canonical_name'], aliases,
                     inputs.get('scope', 'workspace'), inputs['source_ref'], attributes, confidence, time.time()))
                row = executor.db.execute('''SELECT kind,canonical_name,aliases_json,scope,source_ref,attributes_json,confidence
                    FROM nexus_knowledge_entities WHERE entity_id=?''', (inputs['entity_id'],)).fetchone()
            expected = (inputs['kind'], inputs['canonical_name'], aliases, inputs.get('scope', 'workspace'),
                        inputs['source_ref'], attributes, confidence)
            if not row or tuple(row) != expected:
                return ToolResult(False, error='Knowledge entity readback mismatch', evidence={'effect_uncertain': True, 'operation_id': operation_id})
            return ToolResult(True, output={'entity_id': inputs['entity_id'], 'kind': inputs['kind'],
                'canonical_name': inputs['canonical_name'], 'source_ref': inputs['source_ref']}, evidence={
                'operation_id': operation_id, 'verification': 'shared_nexus_database_atomic_entity_readback'})
        except (ValueError, TypeError, RuntimeError) as exc:
            return ToolResult(False, error=type(exc).__name__ + ': approved entity upsert unavailable')

    def verify_admitted(self, inputs, result, executor, operation_id):
        if not result.success:
            return False, 'Knowledge entity upsert did not complete'
        try:
            validate(inputs)
            aliases = json.dumps(inputs.get('aliases', []), ensure_ascii=False, separators=(',', ':'))
            attributes = json.dumps(inputs.get('attributes', {}), sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
            expected = (inputs['kind'], inputs['canonical_name'], aliases, inputs.get('scope', 'workspace'),
                        inputs['source_ref'], attributes, float(inputs.get('confidence', 1.0)))
            with executor.lock:
                row = executor.db.execute('''SELECT kind,canonical_name,aliases_json,scope,source_ref,attributes_json,confidence
                    FROM nexus_knowledge_entities WHERE entity_id=?''', (inputs['entity_id'],)).fetchone()
            return bool(row and tuple(row) == expected), 'Independent shared Knowledge Fabric entity readback'
        except (ValueError, TypeError, KeyError):
            return False, 'Knowledge entity readback unavailable'

    def verify_postconditions(self, inputs, result):
        return False, 'Knowledge entity must be verified against the shared ActionExecutor database'
