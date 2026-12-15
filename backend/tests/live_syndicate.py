"""Opt-in Windows acceptance using installed local Ollama weights and temporary state."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.agents.http_api import EvolutionHttpRuntime
from backend.agents.syndicate import compose, provision_once
from backend.chat_store import ChatStore
from backend.inference.tests.live_ollama import local_adapter


def evaluate():
    with TemporaryDirectory() as tmp, local_adapter() as (adapter, model, digest, _):
        path = Path(tmp)/'state.db'
        chats = ChatStore(path)
        runtime = EvolutionHttpRuntime(db_path=path, chat_store=chats, inference_adapter=adapter)
        try:
            for flag in ('agent_profiles_v1','team_chat_v1'):
                runtime.flags.set_flag(flag,True,reason='isolated test')
            provision_once(runtime)
            chat = chats.mutate('create',{'title':'Proyecto Lirio'})['id']
            routine = compose(runtime,'Crea una rutina cada 2 horas con ATLAS: '
                              'Ejercicio ficticio sin datos privados. Extrae el código de la frase «Flor LIRIO-817, color azul». '
                              'Devuelve solo el código.', chat)['routine']
            service = runtime.routines
            rid = routine['routine_id']
            assert not service.trigger_routine(rid)['executed']
            scheduled = service.resume_routine(rid)
            service.tick_due_routines(now_ms=scheduled['next_run_at_ms'])
            assert service.get_routine(rid)['status']=='awaiting_approval'
            result = service.resolve_approval(rid,True)
            history = service.list_runs(routine_id=rid)
            assert len(history)==1 and history[0]['status']=='completed',(result,history)
            assert 'LIRIO-817' in history[0]['result_summary'],history
            service.pause_routine(rid)
            assert not service.trigger_routine(rid)['executed']
            return dict(result='PASS',model=model,digest=digest,runs=len(history),
                        status=history[0]['status'],readback='LIRIO-817',paused=True)
        finally:
            runtime.close()
            chats.close()


if __name__ == '__main__':
    print(json.dumps(evaluate()))
