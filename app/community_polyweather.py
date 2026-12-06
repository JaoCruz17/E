"""Same-origin, person-only PolyWeather extension. AGPL-3.0-or-later."""
from decimal import InvalidOperation
from pathlib import Path
import threading
from polyweather.server import Desk

_LOCK=threading.RLock()
_DESKS={}
GET_ROUTES={'/feed','/wallet','/city','/markets','/quote','/export','/discover'}
POST_ROUTES={'/paper','/refresh'}


def desk(status_dir):
    key=str(Path(status_dir).resolve())
    with _LOCK:
        if key not in _DESKS:_DESKS[key]=Desk(Path(key)/'polyweather')
        return _DESKS[key]


def dispatch(status_dir,method,path,query=None,body=None):
    route=path.removeprefix('/api/polyweather')
    if route not in (GET_ROUTES if method=='GET' else POST_ROUTES):return {'ok':False,'error':'Rota não encontrada.'},404
    try:
        instance=desk(status_dir)
        result=instance.get(route,query or {}) if method=='GET' else instance.post(route,body)
        return result,200
    except (ValueError,TypeError,InvalidOperation) as exc:
        return {'ok':False,'error':str(exc) if isinstance(exc,ValueError) else 'Entrada inválida.'},400
    except Exception:
        return {'ok':False,'error':'Falha ao consultar ou gravar. Consulte a carteira antes de repetir.'},502
