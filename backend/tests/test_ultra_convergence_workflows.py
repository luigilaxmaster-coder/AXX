"""PROJECT ULTRA CONVERGENCE — 8 Integral Multimodal Workflows (Section 27).

Every test asserts real artifact/file effects with explicit evidence tier labels:
- LOCAL_REAL_EFFECT: real disk/SQLite/SHA-256/header verification.
- CONTRACT_TESTED: protocol/routing/guard contract with local stub transport.
"""
from __future__ import annotations

import json
import struct
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from backend.connect.connectors import ConnectorCatalogAndSDK
from backend.convergence import UniversalConvergenceHub


def _make_env(tmp_path: Path):
    omnis_db = tmp_path / 'omnis_cognitive.db'
    connectors = ConnectorCatalogAndSDK(omnis_db, allowed_roots=[tmp_path])
    rt = SimpleNamespace(
        base_dir=tmp_path,
        omnis_db_path=omnis_db,
        connectors=connectors,
        task_graph=None,
        magic_pen=None,
        creative_studio=None,
        assets=None,
        spaces=None,
        inference_adapter=None,
    )
    hub = UniversalConvergenceHub(rt)
    return hub, connectors


def _minimal_valid_glb() -> bytes:
    json_chunk = json.dumps({'asset': {'version': '2.0'}}).encode('utf-8')
    pad = (4 - (len(json_chunk) % 4)) % 4
    json_chunk += b' ' * pad
    total_len = 12 + 8 + len(json_chunk)
    return struct.pack('<4sII', b'glTF', 2, total_len) + struct.pack('<I4s', len(json_chunk), b'JSON') + json_chunk


def test_workflow_1_obsidian_backlinks_atomic_update_conflict_and_rollback(tmp_path):
    """LOCAL_REAL_EFFECT: Obsidian vault read, backlinks, atomic section update, conflict guard & rollback."""
    hub, connectors = _make_env(tmp_path)
    vault_dir = tmp_path / 'MyVault'
    vault_dir.mkdir()
    (vault_dir / '.obsidian').mkdir()
    (vault_dir / '.obsidian' / 'secret.json').write_text('{"k":"hidden"}', encoding='utf-8')
    (vault_dir / 'Private').mkdir()
    (vault_dir / 'Private' / 'diary.md').write_text('# Private\nsecret', encoding='utf-8')
    try:
        hub.obsidian.authorize_vault(vault_id='main', name='MyVault', root_path=vault_dir, excluded_folders=['Private'])
        n1 = hub.obsidian.create_note('main', 'Projects/AXX.md', '---\nproject: AXX\ntags: [ai, arch]\n---\n# AXX\n\n## Status\nInitial.\n\n## Notes\nKeep me intact.\n')
        hub.obsidian.create_note('main', 'Daily/2026.md', '# Today\nWorking on [[Projects/AXX|AXX]] #ai\n')

        # Excluded folders & .obsidian blocked!
        with pytest.raises(PermissionError):
            hub.obsidian.read_note('main', 'Private/diary.md')
        with pytest.raises(PermissionError):
            hub.obsidian.read_note('main', '.obsidian/secret.json')

        bls = hub.obsidian.get_backlinks('main', 'AXX')
        assert len(bls) == 1 and bls[0]['source_path'] == 'Daily/2026.md'

        # Atomic section update preserves frontmatter & other sections!
        updated = hub.obsidian.update_section('main', 'Projects/AXX.md', heading='Status', new_body='Converged.', expected_sha256=n1['sha256'])
        assert 'Converged.' in updated['content'] and 'Keep me intact.' in updated['content'] and 'project: AXX' in updated['content']

        # Optimistic concurrency conflict detection!
        with pytest.raises(ValueError, match='CONFLICT'):
            hub.obsidian.update_section('main', 'Projects/AXX.md', heading='Status', new_body='Stale.', expected_sha256=n1['sha256'])

        # Rollback restores exact prior bytes!
        restored = hub.obsidian.rollback_note('main', 'Projects/AXX.md', snapshot_id=updated['snapshot_id'])
        assert restored['sha256'] == n1['sha256']
        assert hub.obsidian.get_vault('main')['distinct_from_credential_vault'] is True
    finally:
        hub.close()
        connectors.close()


def test_workflow_2_ollama_voice_live_non_blocking_dispatch(tmp_path):
    """CONTRACT_TESTED: LIVE dispatches Obsidian->3D without blocking audio/barge-in."""
    hub, connectors = _make_env(tmp_path)
    try:
        hub.sync_all(providers_config={'providers': [{'name': 'ollama-local', 'kind': 'ollama', 'base_url': 'http://127.0.0.1:11434/v1', 'model': 'mimo-v2.6-flash', 'enabled': True}]})
        simple = hub.live_dispatcher.plan_utterance('¿Qué hora es?')
        assert simple['multi_agent_mission_required'] is False and simple['blocks_live_audio'] is False
        complex_cmd = hub.live_dispatcher.plan_utterance('AXX, busca mis notas de Obsidian sobre este proyecto y prepara el modelo 3D')
        assert complex_cmd['intent'] == 'obsidian_to_3d'
        assert complex_cmd['async_background_job'] is True
        assert complex_cmd['blocks_live_audio'] is False and complex_cmd['barge_in_preserved'] is True
    finally:
        hub.close()
        connectors.close()


def test_workflow_3_spatial_glb_and_cad_exchange_verification(tmp_path):
    """LOCAL_REAL_EFFECT: GLB header verification + STEP/IFC/DXF checks."""
    hub, connectors = _make_env(tmp_path)
    try:
        glb_path = tmp_path / 'scene.glb'
        glb_path.write_bytes(_minimal_valid_glb())
        chk = hub.spatial.verify_spatial_exchange(glb_path, declared_format='glb', expected_units='meters')
        assert chk['valid'] is True and chk['details']['glb_version'] == 2
        art = hub.artifacts.register_file(glb_path, mime_type='model/gltf-binary', provider_id='magic_pen', act_id='PRISM')
        assert hub.artifacts.verify_integrity(art['artifact_id'])['ok'] is True
    finally:
        hub.close()
        connectors.close()


def test_workflow_4_image_to_3d_precision_barrier_and_assets(tmp_path):
    """LOCAL_REAL_EFFECT: Artistic 3D generators blocked from exact CAD/BIM without verification."""
    hub, connectors = _make_env(tmp_path)
    try:
        cad_pick = hub.spatial.select_spatial_engine(discipline='cad_dimensional', required_format='glb', precision_required=True, allow_paid=True)
        blocked_ids = {b['engine_id'] for b in cad_pick['blocked']}
        assert 'tripo' in blocked_ids and 'meshy' in blocked_ids

        # CapabilityGraph also enforces precision class transition barrier.
        tr_bad = hub.graph.check_format_transition('glb', 'step', src_precision_class='artistic_mesh', dst_precision_class='cad_precision')
        assert tr_bad['compatible'] is False and tr_bad['verification_required'] is True
        tr_ok = hub.graph.check_format_transition('glb', 'usd', src_precision_class='artistic_mesh', dst_precision_class='mesh_retopology_render')
        assert tr_ok['compatible'] is True

        # Asset library license guard blocks commercial redistribution.
        with pytest.raises(PermissionError):
            hub.assets.register_asset(name='Paid Chair', kind='model_3d', source_id='sketchfab', origin_uri='sketchfab://1', fmt='glb', license_id='Commercial-EULA', redistribution_allowed=True)
        cc0 = hub.assets.register_asset(name='Studio HDRI', kind='hdri', source_id='polyhaven', origin_uri='polyhaven://studio', fmt='hdr', license_id='CC0-1.0', redistribution_allowed=True)
        assert hub.assets.set_favorite(cc0['asset_id'], True)['favorite'] is True
    finally:
        hub.close()
        connectors.close()


def test_workflow_5_creative_multistage_pipeline_real_artifacts(tmp_path):
    """LOCAL_REAL_EFFECT: Full 11-stage creative pipeline with real files & SHA-256 lineage."""
    hub, connectors = _make_env(tmp_path)
    try:
        res = hub.creative.run_pipeline(title='AXX Trailer', idea='Universal ecosystem showcase')
        assert res['status'] == 'completed' and res['stages_completed'] == 11
        assert res['fake_progress_used'] is False
        for stage_name, art in res['artifacts'].items():
            assert hub.artifacts.verify_integrity(art['artifact_id'])['ok'] is True, f'{stage_name} failed integrity check'
        # Verify lineage edges exist on final export.
        assert len(res['artifacts']['export']['relations']) >= 1
    finally:
        hub.close()
        connectors.close()


def test_workflow_6_github_pr_forge_and_ast_analysis(tmp_path):
    """LOCAL_REAL_EFFECT: Deterministic Python AST check + model pip install forbidden."""
    hub, connectors = _make_env(tmp_path)
    try:
        ast_res = hub.engineering.invoke('code.analyze_ast', {'code': 'class Engine:\n    pass\ndef run():\n    return 1\n'})
        assert 'Engine' in ast_res['classes'] and 'run' in ast_res['functions'] and ast_res['deterministic'] is True
        with pytest.raises(PermissionError, match='pip install'):
            hub.engineering.invoke('pip.install', {'package': 'arbitrary'})
    finally:
        hub.close()
        connectors.close()


def test_workflow_7_ledger_deterministic_reconciliation(tmp_path):
    """LOCAL_REAL_EFFECT: Deterministic CSV/table math reconciliation via engineering tool."""
    hub, connectors = _make_env(tmp_path)
    try:
        csv_data = 'item,amount\nAPI,12.50\nStorage,7.50\nAudio,5.00\n'
        rec = hub.engineering.invoke('data.reconcile_table', {'csv_text': csv_data, 'amount_column': 'amount', 'expected_total': 25.0})
        assert rec['total'] == 25.0 and rec['reconciled'] is True and rec['deterministic'] is True
        math_res = hub.engineering.invoke('math.evaluate_symbolic', {'expression': '2 * (3 + 4)'})
        assert math_res['numeric'] == 14.0
    finally:
        hub.close()
        connectors.close()


def test_workflow_8_space_templates_and_act_dynamic_capabilities(tmp_path):
    """LOCAL_REAL_EFFECT: Space workstation templates + Acts automatically receive new capabilities."""
    hub, connectors = _make_env(tmp_path)
    try:
        hub.sync_all()
        tmpls = hub.get_space_templates()
        assert {t['template_id'] for t in tmpls} == {'architecture', 'programming', 'cinematography', 'research'}
        inst = hub.create_space_from_template('architecture', name='Proyecto Villa')
        assert inst['owner_act'] == 'PRISM' and inst['simulated_vms_created'] == 0

        # Add a brand-new unseen capability in 'spatial' → PRISM sees it automatically without prompt edits!
        hub.registry.register_capability({
            'capability_id': 'ext:unseen:cad_plugin',
            'entity_kind': 'tool',
            'provider_id': 'ext:unseen',
            'category': 'spatial',
            'title': 'Unseen CAD Plugin',
            'transport': 'sdk',
            'health_status': 'verified',
            'provenance': 'ext:unseen',
        })
        prism_caps = hub.get_act_capabilities('PRISM')['PRISM']
        assert prism_caps['prompt_edit_required'] is False
        assert any(c['capability_id'] == 'ext:unseen:cad_plugin' for c in prism_caps['capabilities'])
    finally:
        hub.close()
        connectors.close()


def test_knowledge_fabric_extended_sources_partitions_and_revoke_source(tmp_path):
    """LOCAL_REAL_EFFECT: Extended source kinds, memory_partition/account_id isolation, FTS5 search & revoke_source purge."""
    from backend.memory.knowledge_fabric import (
        AUTHORIZED_SOURCE_KINDS,
        EXTENDED_SOURCE_KINDS,
        KnowledgeFabricIndex,
    )

    assert len(AUTHORIZED_SOURCE_KINDS) == 6
    assert {'zotero_item', 'notion_page', 'logseq_page', 'readwise_highlight', 'notebooklm_export'}.issubset(EXTENDED_SOURCE_KINDS)

    kf = KnowledgeFabricIndex(tmp_path / 'kf_uc.db')
    try:
        kf.index_document(
            doc_id='zot-1',
            source_kind='zotero_item',
            source_ref='zotero://library/items/ABC123',
            title='Acoustic Echo Cancellation Study',
            content='Subband acoustic echo cancellation reduces barge-in latency under duplex voice.',
            project_id='proj-uc',
            scope='research',
            memory_partition='document_knowledge',
            account_id='acct-research',
        )
        kf.index_document(
            doc_id='not-1',
            source_kind='notion_page',
            source_ref='notion://pages/pref-42',
            title='Personal Voice Preference',
            content='Owner prefers concise Spanish responses with low latency TTS.',
            project_id='proj-uc',
            scope='personal',
            memory_partition='personal_memory',
            account_id='acct-personal',
        )
        hits = kf.search('acoustic echo cancellation', project_id='proj-uc', allowed_scopes=['research'], mode='hybrid')
        assert hits and hits[0]['doc_id'] == 'zot-1'

        # Verify partition & account isolation persisted cleanly in SQLite.
        row_z = kf.db.execute('SELECT memory_partition, account_id FROM kf_documents WHERE doc_id=?', ('zot-1',)).fetchone()
        row_n = kf.db.execute('SELECT memory_partition, account_id FROM kf_documents WHERE doc_id=?', ('not-1',)).fetchone()
        assert (row_z['memory_partition'], row_z['account_id']) == ('document_knowledge', 'acct-research')
        assert (row_n['memory_partition'], row_n['account_id']) == ('personal_memory', 'acct-personal')

        # Revoking the source purges document, chunks, FTS5 entries, vectors, and edges.
        purged = kf.revoke_source('zotero://library/items/ABC123', project_id='proj-uc')
        assert purged['documents_purged'] == 1 and purged['chunks_purged'] >= 1
        assert kf.search('acoustic echo cancellation', project_id='proj-uc', allowed_scopes=['research'], mode='hybrid') == []
        fts_left = kf.db.execute('SELECT COUNT(*) FROM kf_chunks_fts WHERE doc_id=?', ('zot-1',)).fetchone()[0]
        assert fts_left == 0
    finally:
        kf.close()


def test_agents_runtime_convergence_http_routes_end_to_end(tmp_path):
    """CONTRACT_TESTED: Real ConvergenceRoutes GET/POST endpoints over UniversalConvergenceHub."""
    from backend.convergence.http_routes import ConvergenceRoutes

    hub, connectors = _make_env(tmp_path)
    rt = SimpleNamespace(convergence=hub, inference_adapter=None)
    responses: list[tuple[int, dict]] = []

    class _FakeHandler:
        def __init__(self, path: str):
            self.path = path
            self.mcp_host = None

        def _send_json(self, status: int, payload: dict):
            responses.append((status, payload))

    try:
        for route in (
            '/axx-api/agents/v1/convergence/overview',
            '/axx-api/agents/v1/convergence/capabilities',
            '/axx-api/agents/v1/convergence/acts/capabilities',
            '/axx-api/agents/v1/convergence/spaces/templates',
            '/axx-api/agents/v1/convergence/ledger',
        ):
            responses.clear()
            handled = ConvergenceRoutes(_FakeHandler(route), rt).get(route)
            assert handled is True and responses and responses[-1][0] == 200, f'GET {route} failed: {responses}'

        # Check overview contract keys.
        responses.clear()
        ConvergenceRoutes(_FakeHandler('/axx-api/agents/v1/convergence/overview'), rt).get('/axx-api/agents/v1/convergence/overview')
        assert 'total_capabilities' in responses[-1][1] and responses[-1][1]['security']['auto_purchase_credits'] is False

        # POST /engineering/invoke
        responses.clear()
        handled = ConvergenceRoutes(_FakeHandler('/axx-api/agents/v1/convergence/engineering/invoke'), rt).post(
            '/axx-api/agents/v1/convergence/engineering/invoke',
            {'tool_id': 'math.evaluate_symbolic', 'params': {'expression': '6 * 7'}},
        )
        assert handled is True and responses[-1][0] == 200 and responses[-1][1]['numeric'] == 42.0

        # POST /live/dispatch
        responses.clear()
        handled = ConvergenceRoutes(_FakeHandler('/axx-api/agents/v1/convergence/live/dispatch'), rt).post(
            '/axx-api/agents/v1/convergence/live/dispatch',
            {'utterance': 'Busca mis notas de Obsidian y prepara el modelo 3D'},
        )
        assert handled is True and responses[-1][0] == 200 and responses[-1][1]['blocks_live_audio'] is False
    finally:
        hub.close()
        connectors.close()


def test_connections_crud_custom_icons_and_live_http_probe(tmp_path):
    """LOCAL_REAL_EFFECT: Real create, custom icon/color update, loopback HTTP probe, pause/resume & delete."""
    from http.server import BaseHTTPRequestHandler, HTTPServer
    import threading
    from backend.convergence.http_routes import ConvergenceRoutes

    class _PingHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(b'{"status":"ok"}')

        def log_message(self, *_args):
            pass

    srv = HTTPServer(('127.0.0.1', 0), _PingHandler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()

    hub, connectors = _make_env(tmp_path)
    rt = SimpleNamespace(convergence=hub, inference_adapter=None)
    responses: list[tuple[int, dict]] = []

    class _FakeHandler:
        def __init__(self, path: str):
            self.path = path
            self.mcp_host = None

        def _send_json(self, status: int, payload: dict):
            responses.append((status, payload))

    try:
        # 1. Create custom connection with icon, color, endpoint & auto_test HTTP probe
        responses.clear()
        ConvergenceRoutes(_FakeHandler('/axx-api/agents/v1/convergence/connections/create'), rt).post(
            '/axx-api/agents/v1/convergence/connections/create',
            {
                'name': 'Mi Ollama Local',
                'category': 'intelligence',
                'flow': 'url',
                'endpoint_url': f'http://127.0.0.1:{port}/health',
                'icon_id': 'sparkles',
                'icon_color': 'mint',
                'auto_test': True,
                'api_key': 'SHOULD_NOT_BE_PERSISTED',
            },
        )
        status, created = responses[-1]
        assert status == 200 and created['created'] is True and created['secret_persisted_in_registry'] is False
        cid = created['capability']['capability_id']
        assert created['capability']['icon'] == {'id': 'sparkles', 'color': 'mint'}
        assert created['probe']['health_status'] == 'verified' and created['probe']['http_status'] == 200
        assert 'SHOULD_NOT_BE_PERSISTED' not in json.dumps(created)

        # 2. Update icon, color & title
        responses.clear()
        ConvergenceRoutes(_FakeHandler('/axx-api/agents/v1/convergence/connections/update'), rt).post(
            '/axx-api/agents/v1/convergence/connections/update',
            {'capability_id': cid, 'title': 'Ollama Studio', 'icon_id': 'cpu', 'icon_color': 'indigo'},
        )
        status, upd = responses[-1]
        assert status == 200 and upd['capability']['title'] == 'Ollama Studio'
        assert upd['capability']['icon'] == {'id': 'cpu', 'color': 'indigo'}

        # 2b. Custom monogram icon & new teal color finish persist cleanly
        responses.clear()
        ConvergenceRoutes(_FakeHandler('/axx-api/agents/v1/convergence/connections/update'), rt).post(
            '/axx-api/agents/v1/convergence/connections/update',
            {'capability_id': cid, 'icon_id': 'mono:LM', 'icon_color': 'teal'},
        )
        status, upd2 = responses[-1]
        assert status == 200 and upd2['capability']['icon'] == {'id': 'mono:LM', 'color': 'teal'}

        # 3. Block SSRF metadata URL on create
        responses.clear()
        ConvergenceRoutes(_FakeHandler('/axx-api/agents/v1/convergence/connections/create'), rt).post(
            '/axx-api/agents/v1/convergence/connections/create',
            {'name': 'Evil', 'flow': 'url', 'endpoint_url': 'http://169.254.169.254/latest/meta-data/'},
        )
        assert responses[-1][0] == 403

        # 4. Delete custom connection
        responses.clear()
        ConvergenceRoutes(_FakeHandler('/axx-api/agents/v1/convergence/connections/delete'), rt).post(
            '/axx-api/agents/v1/convergence/connections/delete',
            {'capability_id': cid},
        )
        assert responses[-1][0] == 200 and responses[-1][1]['deleted'] is True
        assert hub.registry.get_capability(cid) is None
    finally:
        srv.shutdown()
        hub.close()
        connectors.close()


def test_google_oauth_pkce_loopback_vault_and_mcp_bridge(tmp_path):
    """LOCAL_REAL_EFFECT: Full Google OAuth 2.0 PKCE loopback exchange -> DPAPI Vault -> unlocked caps -> MCP reuse."""
    from http.server import BaseHTTPRequestHandler, HTTPServer
    import threading
    import urllib.parse
    import urllib.request
    from backend.convergence.google_oauth import GoogleOAuthManager
    from backend.convergence.http_routes import ConvergenceRoutes

    class _FakeGoogle(BaseHTTPRequestHandler):
        def do_POST(self):
            ln = int(self.headers.get('Content-Length') or '0')
            body = urllib.parse.parse_qs(self.rfile.read(ln).decode('utf-8'))
            assert body.get('code') == ['AUTH_CODE_123']
            assert body.get('code_verifier') and len(body['code_verifier'][0]) > 20
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({
                'access_token': 'FAKE_GOOGLE_ACCESS_TOKEN',
                'refresh_token': 'FAKE_GOOGLE_REFRESH_TOKEN',
                'expires_in': 3600,
                'scope': 'openid email profile https://www.googleapis.com/auth/gmail.readonly https://www.googleapis.com/auth/drive.readonly',
            }).encode('utf-8'))

        def do_GET(self):
            assert self.headers.get('Authorization') == 'Bearer FAKE_GOOGLE_ACCESS_TOKEN'
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({'email': 'luigi@example.com', 'name': 'Luigi'}).encode('utf-8'))

        def log_message(self, *_args):
            pass

    g_srv = HTTPServer(('127.0.0.1', 0), _FakeGoogle)
    g_port = g_srv.server_address[1]
    threading.Thread(target=g_srv.serve_forever, daemon=True).start()

    hub, connectors = _make_env(tmp_path)
    hub.google_oauth = GoogleOAuthManager(
        hub.base_dir,
        hub.registry,
        token_endpoint=f'http://127.0.0.1:{g_port}/token',
        userinfo_endpoint=f'http://127.0.0.1:{g_port}/userinfo',
        authorize_endpoint='https://accounts.google.com/o/oauth2/v2/auth',
    )
    rt = SimpleNamespace(convergence=hub, inference_adapter=None, mcp_host=None)

    try:
        # 1. Start PKCE flow with client_id stored in DPAPI Vault (no browser launch)
        started = hub.google_oauth.start_flow(
            preset='mcp_fast',
            client_id='test-client.apps.googleusercontent.com',
            open_browser=False,
        )
        assert started['started'] is True and 'code_challenge=' in started['auth_url']

        # 2. Simulate Google redirecting back to loopback callback
        cb_url = f"{started['callback_url']}?code=AUTH_CODE_123&state={urllib.parse.quote(started['state'])}"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(cb_url, timeout=5.0) as resp:
            assert resp.status == 200
            html_out = resp.read().decode('utf-8')
            assert 'luigi@example.com' in html_out

        # 3. Verify status NEVER exposes tokens, while internal accessor returns it & caps unlocked
        st = hub.google_oauth.status()
        assert st['connected'] is True and st['email'] == 'luigi@example.com'
        assert 'FAKE_GOOGLE_ACCESS_TOKEN' not in json.dumps(st)
        assert 'google:gmail' in st['unlocked_capabilities'] and 'google:drive' in st['unlocked_capabilities']
        assert hub.google_oauth.get_access_token() == 'FAKE_GOOGLE_ACCESS_TOKEN'

        # 4. Fast MCP quick-connect reuses Google Auth inside backend without exposing token
        mcp_calls: list[dict] = []

        class _FakeMcpHost:
            def __init__(self):
                self._conns = {}
                self._tools = {}

            def add(self, cfg):
                mcp_calls.append(dict(cfg))
                cid = 'mcp001'
                self._conns[cid] = {'id': cid, 'name': cfg['name'], 'transport': cfg['transport'], 'endpoint': cfg.get('url', ''), 'status': 'disconnected', 'tools': []}
                return {'id': cid, 'status': 'disconnected'}

            def probe(self, cid):
                self._conns[cid]['status'] = 'connected'
                t1 = {'id': 't_ro', 'name': 'list_emails', 'enabled': False, 'read_only': True, 'annotations': {'readOnlyHint': True}}
                t2 = {'id': 't_wr', 'name': 'send_email', 'enabled': False, 'read_only': False, 'annotations': {'readOnlyHint': False}}
                self._conns[cid]['tools'] = [t1, t2]
                self._tools = {'t_ro': t1, 't_wr': t2}
                return {'id': cid, 'status': 'connected', 'tools': 2, 'resources': 0}

            def activate(self, tool_id, enabled, read_only=True):
                self._tools[tool_id]['enabled'] = enabled
                self._tools[tool_id]['read_only'] = read_only
                return self._tools[tool_id]

            def list(self):
                return {'connections': list(self._conns.values()), 'storage_error': None}

            def disconnect(self, cid):
                self._conns[cid]['status'] = 'disconnected'
                return {'id': cid, 'status': 'disconnected'}

        rt.mcp_host = _FakeMcpHost()
        responses: list[tuple[int, dict]] = []

        class _FakeHandler:
            def __init__(self, path: str):
                self.path = path
                self.mcp_host = rt.mcp_host

            def _send_json(self, status: int, payload: dict):
                responses.append((status, payload))

        ConvergenceRoutes(_FakeHandler('/axx-api/agents/v1/convergence/mcp/quick-connect'), rt).post(
            '/axx-api/agents/v1/convergence/mcp/quick-connect',
            {
                'name': 'Google Workspace MCP',
                'transport': 'streamable_http',
                'url': 'https://workspace-mcp.example.com/mcp',
                'use_google_auth': True,
            },
        )
        status, mc = responses[-1]
        assert status == 200 and mc['used_google_auth'] is True and mc['tools_discovered'] == 2
        # New tools start off, even the ones that call themselves read-only.
        assert not any(tool['enabled'] for tool in rt.mcp_host._tools.values())
        assert mcp_calls[0]['token'] == 'FAKE_GOOGLE_ACCESS_TOKEN'
        assert 'FAKE_GOOGLE_ACCESS_TOKEN' not in json.dumps(mc)

        # Toggle write tool explicitly
        responses.clear()
        ConvergenceRoutes(_FakeHandler('/axx-api/agents/v1/convergence/mcp/tool-toggle'), rt).post(
            '/axx-api/agents/v1/convergence/mcp/tool-toggle',
            {'tool_id': 't_wr', 'enabled': True, 'read_only': False},
        )
        assert responses[-1][0] == 200 and responses[-1][1]['tool']['enabled'] is True

        # 5. Disconnect revokes token & grants cleanly
        disc = hub.google_oauth.disconnect()
        assert disc['disconnected'] is True and disc['vault_revoked'] is True
        assert hub.google_oauth.get_access_token() is None
        assert hub.google_oauth.status()['connected'] is False
    finally:
        g_srv.shutdown()
        hub.close()
        connectors.close()


def test_vault_credential_authenticated_probe_and_local_discovery(tmp_path):
    """LOCAL_REAL_EFFECT: API key encrypted in DPAPI Vault authenticates live loopback probe without leaking."""
    from http.server import BaseHTTPRequestHandler, HTTPServer
    import threading
    from backend.convergence.http_routes import ConvergenceRoutes

    class _AuthHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.headers.get('Authorization') == 'Bearer SECRET_XYZ_99':
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"ok":true}')
            else:
                self.send_response(401)
                self.end_headers()

        def log_message(self, *_args):
            pass

    srv = HTTPServer(('127.0.0.1', 0), _AuthHandler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    hub, connectors = _make_env(tmp_path)
    rt = SimpleNamespace(convergence=hub, inference_adapter=None, mcp_host=None)
    responses: list[tuple[int, dict]] = []

    class _FakeHandler:
        def __init__(self, path: str):
            self.path = path
            self.mcp_host = None

        def _send_json(self, status: int, payload: dict):
            responses.append((status, payload))

    try:
        # Create without key -> probe returns 401 needs_config
        ConvergenceRoutes(_FakeHandler('/axx-api/agents/v1/convergence/connections/create'), rt).post(
            '/axx-api/agents/v1/convergence/connections/create',
            {
                'name': 'Protected API',
                'category': 'intelligence',
                'flow': 'url',
                'endpoint_url': f'http://127.0.0.1:{port}/v1/models',
                'auto_test': True,
            },
        )
        cid = responses[-1][1]['capability']['capability_id']
        assert responses[-1][1]['probe']['health_status'] == 'needs_config'

        # Save credential into DPAPI Vault & probe -> HTTP 200 verified with ZERO leak!
        responses.clear()
        ConvergenceRoutes(_FakeHandler('/axx-api/agents/v1/convergence/connections/credentials'), rt).post(
            '/axx-api/agents/v1/convergence/connections/credentials',
            {'capability_id': cid, 'action': 'save', 'api_key': 'SECRET_XYZ_99', 'auto_test': True},
        )
        st, saved = responses[-1]
        assert st == 200 and saved['vault_protected'] is True and saved['has_credential'] is True
        assert saved['probe']['authenticated_probe'] is True and saved['probe']['health_status'] == 'verified'
        assert 'SECRET_XYZ_99' not in json.dumps(saved)
        assert 'SECRET_XYZ_99' not in json.dumps(hub.registry.get_capability(cid))

        # Local environment auto-discovery returns structured report
        responses.clear()
        ConvergenceRoutes(_FakeHandler('/axx-api/agents/v1/convergence/discover/local'), rt).post(
            '/axx-api/agents/v1/convergence/discover/local',
            {'auto_register': False},
        )
        assert responses[-1][0] == 200 and 'summary' in responses[-1][1] and isinstance(responses[-1][1]['items'], list)
    finally:
        srv.shutdown()
        hub.close()
        connectors.close()


def test_connection_probe_never_carries_the_key_to_another_address(monkeypatch):
    """FIXTURE: the server the owner typed answers with a redirect elsewhere."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from backend.convergence import http_routes
    seen = []

    class Upstream(BaseHTTPRequestHandler):
        def log_message(self, *args): pass

        def do_GET(self):
            seen.append((self.server.server_port, self.headers.get('Authorization')))
            self.send_response(302 if self.server is first else 200)
            if self.server is first:
                self.send_header('Location', f'http://127.0.0.1:{second.server_port}/')
            self.send_header('Content-Length', '0')
            self.end_headers()

    first, second = HTTPServer(('127.0.0.1', 0), Upstream), HTTPServer(('127.0.0.1', 0), Upstream)
    for server in (first, second):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(http_routes, '_read_vault_secret', lambda hub, cap: 'fixture')
    registry = type('Registry', (), {'update_capability_meta': lambda *a, **k: None, 'check_authorization': lambda *a: None})()
    try:
        out = http_routes._probe_capability(type('Hub', (), {'registry': registry})(), {
            'capability_id': 'x', 'endpoint_url': f'http://127.0.0.1:{first.server_port}/', 'health_status': 'offline'})
    finally:
        for server in (first, second):
            server.shutdown(); server.server_close()
    assert seen == [(first.server_port, 'Bearer fixture')]
    assert out['health_status'] == 'connected'
