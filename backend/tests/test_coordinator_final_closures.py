"""Coordinator tests for Sections 2, 3, and 10:
- Concurrent revocation vs in-flight NexusCognitiveRuntime.execute cleanup
- Repeated open/write/close handle symmetry
- F-005 real local video keyframe + timestamp analysis
- F-013 entity preservation diff
- K-002 stimulus arbitration & inference rate budget
- F-050 automatic post-response verification hook
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import gc
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.agents.http_api import EvolutionHttpRuntime


def _win_handles() -> int:
    if os.name != 'nt':
        return 0
    k32 = ctypes.WinDLL('kernel32', use_last_error=True)
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    k32.GetProcessHandleCount.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    k32.GetProcessHandleCount.restype = wintypes.BOOL
    h = wintypes.DWORD(0)
    k32.GetProcessHandleCount(k32.GetCurrentProcess(), ctypes.byref(h))
    return int(h.value)


class CoordinatorFinalClosuresTests(unittest.TestCase):
    def test_concurrent_inflight_revocation_never_drops_cancellation_and_leaks_zero(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            w = Path(tmp)
            rt = EvolutionHttpRuntime(w / 'rev.db', storage_dir=w / 'evo')
            try:
                plan = rt.nexus.plan(
                    instruction='Search docs and check calendar for project',
                    conversation_id='conv-rev',
                    mode='command',
                    hints={'required_families': ['search.universal', 'doc.studio']},
                )
                pid = plan['plan_id']
                started = threading.Event()
                orig_dispatch = rt.nexus._dispatch_family_step

                def _slow_dispatch(**kwargs):
                    started.set()
                    time.sleep(0.15)
                    return orig_dispatch(**kwargs)

                rt.nexus._dispatch_family_step = _slow_dispatch
                out: dict = {}

                def _run():
                    out['res'] = rt.nexus.execute(
                        plan_id=pid,
                        instruction='Search docs and check calendar for project',
                        conversation_id='conv-rev',
                        mode='command',
                        confirm_sensitive=True,
                        # Context may narrow the runtime's existing root; it
                        # cannot grant the parent temporary directory.
                        context_refs={'allowed_roots': [str(rt.base_dir)], 'doc.studio': {'output_path': str(rt.base_dir / 'o.pdf'), 'kind': 'pdf', 'title': 'T', 'sections': ['a']}},
                    )

                t = threading.Thread(target=_run)
                t.start()
                self.assertTrue(started.wait(timeout=3.0))
                rev = rt.nexus.revoke_plan(pid, reason='concurrent_test')
                self.assertEqual(rev['status'], 'revoked')
                t.join(timeout=5.0)
                self.assertFalse(t.is_alive(), 'Revoked execution must terminate before runtime cleanup')
                self.assertEqual(out['res']['status'], 'revoked')
                self.assertEqual(len(rt.nexus._revocation_events), 0)
            finally:
                rt.close()

    def test_repeated_runtime_reopen_and_close_handles_stay_constant(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            w = Path(tmp)
            dbp = w / 'cyc.db'
            counts = []
            for i in range(6):
                rt = EvolutionHttpRuntime(dbp, storage_dir=w / 'evo')
                rt.governance.save_prompt_template(slash_cmd=f'p{i}', title='T', template_text='hello {{x}}')
                rt.close()
                gc.collect()
                counts.append(_win_handles())
            if os.name == 'nt':
                self.assertEqual(counts[-1], counts[1])

    def test_f005_video_keyframes_f013_diff_k002_arbitration_and_f050_auto_verify(self) -> None:
        import cv2
        import numpy as np

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            w = Path(tmp)
            rt = EvolutionHttpRuntime(w / 'mat.db', storage_dir=w / 'evo')
            try:
                vid = w / 'sample.avi'
                writer = cv2.VideoWriter(str(vid), cv2.VideoWriter_fourcc(*'MJPG'), 5.0, (160, 120))
                for f_idx in range(15):
                    frame = np.zeros((120, 160, 3), dtype=np.uint8)
                    if f_idx < 5:
                        frame[:, :] = (200, 30, 30)
                    elif f_idx < 10:
                        frame[:, :] = (30, 200, 30)
                    else:
                        frame[:, :] = (30, 30, 220)
                    cv2.rectangle(frame, (20, 20), (120, 100), (255, 255, 255), 2)
                    writer.write(frame)
                writer.release()

                vres = rt.nexus.maturity.analyze_authorized_video(
                    video_path=vid,
                    question='database latency',
                    subtitle_cues=[{'start': 1.2, 'text': 'Notice database latency improved here'}],
                    sample_interval_s=1.0,
                )
                self.assertGreaterEqual(vres['keyframes_sampled'], 3)
                self.assertEqual(vres['keyframes'][0]['timestamp_label'], '00:00.00')
                self.assertEqual(len(vres['matched_cues']), 1)

                dres = rt.nexus.maturity.diff_translation_entities(
                    source_text='Deploy ServiceA on port 8080 by 2026-12-08.',
                    revised_text='Deploy ServiceA cleanly on port 8080 by 2026-12-08.',
                )
                self.assertTrue(dres['all_entities_preserved'])
                self.assertIn('ServiceA', dres['entities_preserved'])
                self.assertIn('--- source', dres['unified_diff'])

                kres = rt.nexus.maturity.arbitrate_stimuli(
                    stimuli=[
                        {'id': 's1', 'source': 'password_manager', 'relevance': 1.0, 'urgency': 1.0},
                        {'id': 's2', 'source': 'code_lsp', 'relevance': 0.9, 'urgency': 0.9},
                        {'id': 's3', 'source': 'rss_feed', 'relevance': 0.2, 'urgency': 0.1},
                        {'id': 's4', 'source': 'sentinel_uia', 'relevance': 0.8, 'urgency': 0.7},
                    ],
                    max_inferences_per_sec=2.0,
                    window_seconds=1.0,
                )
                self.assertFalse(kres['per_frame_llm_inference'])
                self.assertEqual(kres['accepted_count'], 2)
                self.assertEqual([x['id'] for x in kres['accepted']], ['s2', 's4'])

                fres = rt.nexus.maturity.auto_verify_chat_response(
                    response_text='Latency dropped to 12.4 ms on SQLite WAL.',
                    evidence_sources=[{'uri': 'bench://1', 'text': 'Latency dropped to 12.4 ms on SQLite WAL.'}],
                )
                self.assertTrue(fres['auto_verified'])
            finally:
                rt.close()


if __name__ == '__main__':
    unittest.main()
