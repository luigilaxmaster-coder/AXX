"""Desktop-only management routes, behind AxxBridgeHandler's host authentication."""
import urllib.parse
import base64
import json
from .pairing_qr import pairing_qr_base64


def checked_appearance(value):
    required = {'settings','studio','camera','finish'}
    if not isinstance(value,dict) or not required <= set(value) or set(value) - required - {'activity'} or len(json.dumps(value)) > 16000:
        raise ValueError('Invalid appearance')
    if 'activity' in value:
        activity = value['activity']
        if not isinstance(activity,dict) or set(activity) != {'state','moving'} or not isinstance(activity['moving'],bool) or activity['state'] not in {'idle','listening','thinking','speaking','processing','approval','paused','success','error','notification','focus','transform','offline','cancelled'}:
            raise ValueError('Invalid character state')
    return value


class MobileHTTP:
    def __init__(self, handler):
        self.h = handler
        self.gateway = getattr(handler.server, 'mobile', None)

    def get(self, path):
        if not path.startswith('/axx-api/mobile/'):
            return False
        if not self.gateway:
            self.h._send_json(503, {'error': {'code':'MOBILE_UNAVAILABLE'}})
        elif path == '/axx-api/mobile/status':
            self.h._send_json(200, self.gateway.status())
        elif path == '/axx-api/mobile/files/status':
            self.h._send_json(200, self.gateway.transfers.status())
        elif path == '/axx-api/mobile/transfers':
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.h.path).query)
            if set(query) != {'transfer_id'} or len(query['transfer_id']) != 1:
                raise ValueError('transfer_id required')
            self.h._send_json(200, self.gateway.transfers.get(query['transfer_id'][0]))
        elif path == '/axx-api/mobile/snapshot':
            self.h._send_json(200, self.gateway.shared.snapshot())
        elif path == '/axx-api/mobile/voice/status':
            self.h._send_json(200, self.gateway.voice.status())
        elif path == '/axx-api/mobile/ambient/status':
            self.h._send_json(200, self.gateway.ambient_audio.status())
        elif path == '/axx-api/mobile/control/status':
            self.h._send_json(200, self.gateway.control.status())
        elif path == '/axx-api/mobile/avatar/events':
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.h.path).query)
            if set(query) != {'since'} or len(query['since']) != 1 or not query['since'][0].isdecimal():
                raise ValueError('since must be a nonnegative integer')
            self.h._send_json(200, self.gateway.avatar_events(int(query['since'][0])))
        elif path == '/axx-api/mobile/work/pending':
            self.h._send_json(200, self.gateway.pending_work())
        else:
            self.h._send_json(404, {'error': {'code':'NOT_FOUND'}})
        return True

    def post(self, path, body):
        if not path.startswith('/axx-api/mobile/'):
            return False
        if not self.gateway:
            self.h._send_json(503, {'error': {'code':'MOBILE_UNAVAILABLE'}})
            return True
        if path == '/axx-api/mobile/files/permissions':
            result = self.gateway.transfers.configure(body)
        elif path in ('/axx-api/mobile/files/search', '/axx-api/mobile/files/browse'):
            if 'device_id' not in body:
                raise ValueError('device_id required')
            action = self.gateway.transfers.browse if path.endswith('/browse') else self.gateway.transfers.search
            result = action(body['device_id'], {k: v for k, v in body.items() if k != 'device_id'})
        elif path == '/axx-api/mobile/files/export':
            result = self.gateway.transfers.export(body)
        elif path == '/axx-api/mobile/files/save':
            result = self.gateway.transfers.save_downloads(body)
        elif path == '/axx-api/mobile/files/remove':
            result = self.gateway.transfers.remove(body)
        elif path in ('/axx-api/mobile/transfers/create', '/axx-api/mobile/transfers/chunk',
                      '/axx-api/mobile/transfers/pause', '/axx-api/mobile/transfers/resume',
                      '/axx-api/mobile/transfers/cancel', '/axx-api/mobile/transfers/finish', '/axx-api/mobile/transfers/receipt'):
            action = path.rsplit('/', 1)[1]
            payload = {k: v for k, v in body.items() if k != 'device_id'}
            device_id = body.get('device_id') if action == 'create' else self.gateway.transfers._load(body.get('transfer_id'))['device_id']
            result = (self.gateway.transfers.create(device_id, payload) if action == 'create'
                      else self.gateway.transfers.chunk(device_id, payload) if action == 'chunk'
                      else self.gateway.transfers.action(action, device_id, payload))
        elif path == '/axx-api/mobile/network':
            if set(body) != {'mode'} or not self.h.server.host_owned:
                raise ValueError('Selecciona la red desde Axx en la PC.')
            try:
                result = self.gateway.set_network_mode(body['mode'])
            except RuntimeError as exc:
                raise ValueError(str(exc)) from exc
            if 'pairing_uri' in result:
                result['qr_svg_base64'] = pairing_qr_base64(result['pairing_uri'])
        elif path == '/axx-api/mobile/start':
            if body:
                raise ValueError('Activation does not accept client parameters')
            if not self.h.server.host_owned:
                raise ValueError('Enable mobile access from desktop Axx')
            try:
                result = self.gateway.start()
            except RuntimeError as exc:
                raise ValueError(str(exc)) from exc
            if 'pairing_uri' in result:
                result['qr_svg_base64'] = pairing_qr_base64(result['pairing_uri'])
        elif path == '/axx-api/mobile/stop':
            result = self.gateway.set_always_access(False)
        elif path == '/axx-api/mobile/always-access':
            if set(body) != {'enabled'} or type(body['enabled']) is not bool:
                raise ValueError('enabled must be a boolean')
            try:
                result = self.gateway.set_always_access(body['enabled'])
            except RuntimeError as exc:
                raise ValueError(str(exc)) from exc
        elif path == '/axx-api/mobile/work/approve':
            result = self.gateway.approve_work(body)
        elif path == '/axx-api/mobile/revoke':
            if set(body) != {'device_id'} or not isinstance(body['device_id'], str):
                raise ValueError('device_id required')
            result = {'revoked': self.gateway.revoke(body['device_id'])}
        elif path.startswith('/axx-api/mobile/ambient/'):
            if not self.gateway.httpd or not self.h.server.host_owned:
                raise ValueError('Ambient audio requires the active desktop host')
            relay = self.gateway.ambient_audio
            if path == '/axx-api/mobile/ambient/approve' and set(body) == {'session_id'}:
                result = relay.approve_on_pc(body['session_id'])
            elif path == '/axx-api/mobile/ambient/heartbeat' and set(body) == {'session_id'}:
                result = relay.heartbeat(body['session_id'], 'pc')
            elif path == '/axx-api/mobile/ambient/stop' and set(body) == {'session_id'}:
                result = relay.stop(body['session_id'])
            elif path == '/axx-api/mobile/ambient/audio' and set(body) == {'session_id', 'sequence', 'pcm'}:
                if not isinstance(body['pcm'], str) or len(body['pcm']) > 43000: raise ValueError('Invalid audio chunk')
                relay.write(body['session_id'], 'pc', body['sequence'], base64.b64decode(body['pcm'], validate=True))
                result = {'accepted': True}
            elif path == '/axx-api/mobile/ambient/read' and set(body) == {'session_id'}:
                chunk = relay.read(body['session_id'], 'pc')
                result = None if chunk is None else {'sequence': chunk[0], 'pcm': base64.b64encode(chunk[1]).decode('ascii')}
            elif path == '/axx-api/mobile/ambient/transcript' and set(body) == {'session_id', 'text'}:
                result = {'sequence': relay.publish_transcript(body['session_id'], body['text'])}
            else: raise ValueError('Invalid ambient audio request')
        elif path == '/axx-api/mobile/voice/toggle':
            if not self.gateway.httpd:raise ValueError('Enable mobile access before using remote voice')
            result = self.gateway.voice.toggle(body)
        elif path == '/axx-api/mobile/tools-permission':
            if set(body)!={'device_id','enabled'}:raise ValueError('device_id and enabled required')
            result={'scopes':self.gateway.store.set_tool_permission(body['device_id'],body['enabled'])}
            if not body['enabled']:self.gateway.voice.disconnect(body['device_id'])
            self.gateway.emit_event('grant.changed', {'_device_id': body['device_id'], 'scopes': result['scopes']})
        elif path == '/axx-api/mobile/input-permission':
            if set(body)!={'device_id','enabled'}:raise ValueError('device_id and enabled required')
            result={'scopes':self.gateway.store.set_input_permission(body['device_id'],body['enabled'])}
            if not body['enabled']:
                self.gateway.control.disconnect(body['device_id'])
                self.gateway.clear_avatar_device(body['device_id'])
            self.gateway.emit_event('grant.changed', {'_device_id': body['device_id'], 'scopes': result['scopes']})
        elif path == '/axx-api/mobile/control/material':
            result=self.gateway.control.material(body)
        elif path == '/axx-api/mobile/control/cancel':
            if body:raise ValueError('Cancellation does not accept parameters')
            result=self.gateway.control.release(reason='local_cancel')
        elif path == '/axx-api/mobile/voice/confirm':
            if set(body)!={'session_id','text'}:raise ValueError('session_id and text required')
            result = self.gateway.voice.confirm(body['session_id'],body['text'])
        elif path == '/axx-api/mobile/voice/claim':
            if set(body)!={'session_id','conversation_id'}:raise ValueError('Session and conversation are required')
            result = self.gateway.voice.claim(body['session_id'],body['conversation_id'])
        elif path == '/axx-api/mobile/voice/finish':
            if set(body)!={'session_id','result'}:raise ValueError('Session and result are required')
            result = self.gateway.voice.finish(body['session_id'],body['result'])
        elif path == '/axx-api/mobile/voice/cancel':
            if set(body)!={'session_id'}:raise ValueError('session_id required')
            result = self.gateway.voice.cancel(body['session_id'])
        elif path == '/axx-api/mobile/media':
            result = self.gateway.widgets.set_media(body)
        elif path == '/axx-api/mobile/appearance':
            checked = checked_appearance(body)
            self.gateway.update_appearance(checked)
            result = {'updated':True}
        elif path == '/axx-api/mobile/messages':
            if set(body) - {'messages', 'conversation_id', 'inference', 'appearance', 'share_history', 'memory_scope', 'memory_context_id', 'chat_tools'} or not {'messages','conversation_id','inference'} <= set(body):
                raise ValueError('messages required')
            inference = body['inference']
            if not isinstance(inference, dict) or not {'provider','provider_name','model'} <= set(inference) or set(inference) - {'provider','provider_name','model','selection_mode','chat_tools'} or any((not isinstance(v,str) or len(v)>200) for k, v in inference.items() if k != 'chat_tools'):
                raise ValueError('Invalid inference settings')
            if 'chat_tools' in inference and type(inference['chat_tools']) is not bool:
                raise ValueError('chat_tools must be a boolean')
            if 'chat_tools' in body and type(body['chat_tools']) is not bool:
                raise ValueError('chat_tools must be a boolean')
            if inference.get('selection_mode', 'manual') not in ('manual', 'automatic_free'):
                raise ValueError('Invalid selection mode')
            if type(body.get('share_history', True)) is not bool:
                raise ValueError('share_history must be a boolean')
            prefs = dict(inference)
            if 'chat_tools' in body:
                prefs['chat_tools'] = body['chat_tools']
            appearance = body.get('appearance')
            if appearance is not None:
                appearance = checked_appearance(appearance)
            share_history = body.get('share_history', True)
            self.gateway.update_desktop_state(share_history=share_history, preferences=prefs, appearance=appearance)
            before_cursor = self.gateway.shared.cursor_bounds()[1]
            result = self.gateway.shared.merge_messages(body['messages'] if self.gateway.share_history else [], 'desktop', body['conversation_id'], activate=True,
                memory_scope=body.get('memory_scope'),memory_context_id=body.get('memory_context_id'))
            if self.gateway.shared.cursor_bounds()[1] > before_cursor:
                self.gateway.notify_events()
            if not self.gateway.share_history:
                result = {'conversation_id':body['conversation_id'],'messages':[]}
        else:
            self.h._send_json(404, {'error': {'code':'NOT_FOUND'}})
            return True
        self.h._send_json(200, result)
        return True
