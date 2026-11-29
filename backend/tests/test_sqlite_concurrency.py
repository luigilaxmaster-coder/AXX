"""Shared production connections must return the correct task under concurrent reads.

Regression: CPython #118172 can reuse a cached statement across threads and
return another query's rows, or SQLITE_MISUSE, despite serialized SQLite mode.
"""
import ast
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import threading
import unittest

from backend.actions.executor import ActionExecutor
from backend.anticipation import AnticipationService
from backend.commands import CommandService
from backend.memory import task_memory


class SharedSQLiteTests(unittest.TestCase):
    def test_memory_and_status_reads_keep_their_task_and_generation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            executor = ActionExecutor(root / 'state.db', root / 'artifacts')
            commands = CommandService(executor)
            service = AnticipationService(commands)
            try:
                db = service.db
                with db:
                    db.execute('CREATE TABLE chat_conversations(id TEXT PRIMARY KEY,connect_id TEXT,memory_context_required INTEGER)')
                    db.execute('CREATE TABLE chat_messages(conversation_id TEXT,memory_dependencies TEXT,invalidated INTEGER,memory_generation INTEGER,requires_review INTEGER)')
                    for index in range(24):
                        owner, generation = f'task-{index}', index % 4
                        db.execute('INSERT INTO memory_task_scopes VALUES (?,?,0,NULL,NULL,NULL)', (owner, generation))
                        db.execute('INSERT INTO chat_conversations VALUES (?,?,1)', (owner, f'context-{index}'))
                        dependency = {'task_id': f'task-{(index+1)%24}', 'generation': ((index+1)%24) % 4}
                        db.execute('INSERT INTO chat_messages VALUES (?,?,0,?,0)', (owner, json.dumps([dependency]), generation))
                barrier = threading.Barrier(6)

                def reader(offset):
                    barrier.wait(timeout=10)
                    for step in range(120):
                        index = (step + offset) % 24
                        expected = {'task_id': f'task-{index}', 'generation': index % 4}
                        self.assertEqual(task_memory.assert_context(db, expected, f'context-{index}'), expected)
                        self.assertEqual(task_memory.state(db, expected['task_id'])['generation'], index % 4)
                        if step % 20 == 0:
                            self.assertIsInstance(service.status()['suggestions'], list)

                with ThreadPoolExecutor(max_workers=6) as pool:
                    list(pool.map(reader, range(6)))
                self.assertEqual(db.execute('PRAGMA quick_check').fetchone()[0], 'ok')
                self.assertEqual(db.execute('SELECT COUNT(*) FROM memory_task_scopes').fetchone()[0], 24)
            finally:
                service.close()
                commands.close()
                executor.close()

    def test_every_shared_backend_connection_disables_statement_reuse(self):
        root = Path(__file__).resolve().parents[1]
        checked = 0
        for path in root.rglob('*.py'):
            if 'tests' in path.relative_to(root).parts:
                continue
            for call in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
                if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Attribute):
                    continue
                if not isinstance(call.func.value, ast.Name) or (call.func.value.id, call.func.attr) != ('sqlite3', 'connect'):
                    continue
                options = {item.arg: item.value.value for item in call.keywords if isinstance(item.value, ast.Constant)}
                if options.get('check_same_thread') is False:
                    checked += 1
                    self.assertEqual(options.get('cached_statements'), 0, f'{path}:{call.lineno}')
        self.assertGreater(checked, 0)


if __name__ == '__main__':
    unittest.main()
