"""OpenRouter setup for the community extension. AGPL-3.0-or-later.
Only fixed HTTPS endpoints; secrets never appear in responses or source archives.
"""
from __future__ import annotations
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import urllib.error
import urllib.request

_LOCK = threading.RLock()
_CATALOG = None
_CATALOG_AT = 0


def config_dir():
    return Path(os.environ.get('VO_OPENCODE_CONFIG_DIR') or Path.home()/'.local/share/vo-openrouter/config').expanduser()


def key_path():
    return config_dir().parent/'openrouter.key'


def _read_config(*, strict=False):
    try:
        cfg = json.loads((config_dir()/'opencode.json').read_text())
        if not isinstance(cfg, dict):
            raise ValueError('Configuração precisa ser um objeto JSON.')
        return cfg
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        if strict:
            raise
        return {}


def _stage_private(path, data):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, name = tempfile.mkstemp(prefix='.setup-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as handle:
            os.fchmod(handle.fileno(), 0o600)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        return Path(name)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


class _RecoveryError(OSError):
    """Recovery copies must remain available if the storage also rejects rollback."""


def _save_private_pair(key, cfg):
    # Stage both replacements and recovery copies before touching either live file.
    # This rolls back write errors, not process/power loss between two renames.
    staged, backups, replaced = {}, {}, []
    recovery_failed = False
    try:
        for path, data in ((key_path(), key.encode()),
                           (config_dir()/'opencode.json', json.dumps(cfg, indent=2).encode())):
            try:
                previous = path.read_bytes()
            except FileNotFoundError:
                previous = None
            if previous is not None:
                backups[path] = _stage_private(path, previous)
            staged[path] = _stage_private(path, data)
        try:
            for path, temporary in staged.items():
                os.replace(temporary, path)
                replaced.append(path)
        except OSError:
            try:
                for path in reversed(replaced):
                    if path in backups:
                        os.replace(backups[path], path)
                    else:
                        path.unlink(missing_ok=True)
            except OSError as exc:
                recovery_failed = True
                raise _RecoveryError('Private setup recovery failed') from exc
            raise
    finally:
        for temporary in (*staged.values(), *(() if recovery_failed else backups.values())):
            temporary.unlink(missing_ok=True)


def _updated_config(cfg, model):
    # Only fields managed by this screen change. Existing permission policy is
    # deliberate user configuration; never broaden a more restrictive policy.
    cfg.setdefault('$schema', 'https://opencode.ai/config.json')
    cfg['model'] = 'openrouter/'+model
    cfg.setdefault('autoupdate', False)
    cfg.setdefault('permission', {'*':'deny', 'read':'allow', 'glob':'allow',
                                  'grep':'allow', 'external_directory':'deny'})
    enabled = cfg.setdefault('enabled_providers', ['openrouter'])
    if not isinstance(enabled, list) or not all(isinstance(p, str) for p in enabled):
        raise ValueError('Lista de provedores inválida.')
    if 'openrouter' not in enabled:
        enabled.append('openrouter')
    provider = cfg.setdefault('provider', {})
    if not isinstance(provider, dict):
        raise ValueError('Provedores inválidos.')
    router = provider.setdefault('openrouter', {})
    if not isinstance(router, dict):
        raise ValueError('OpenRouter inválido.')
    options = router.setdefault('options', {})
    if not isinstance(options, dict):
        raise ValueError('Opções do OpenRouter inválidas.')
    options['apiKey'] = '{file:'+str(key_path())+'}'
    return cfg


def _request(url, key=None):
    headers={'Accept':'application/json', 'User-Agent':'Virtual-Office-Community-Setup/1.0'}
    if key:
        headers['Authorization']='Bearer '+key
    req=urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as response:
        raw=response.read(6_000_001)
        if len(raw)>6_000_000:
            raise ValueError('Resposta excede o limite de tamanho.')
        return json.loads(raw)


def models():
    global _CATALOG, _CATALOG_AT
    with _LOCK:
        if _CATALOG is not None and time.monotonic()-_CATALOG_AT<300:
            return _CATALOG
    data=_request('https://openrouter.ai/api/v1/models')
    rows=[]
    for item in data.get('data',[]):
        if 'tools' not in (item.get('supported_parameters') or []):
            continue
        pricing=item.get('pricing') or {}
        rows.append({'id':item['id'], 'name':item.get('name') or item['id'],
                     'inputPerMillion':_price(pricing.get('prompt')),
                     'outputPerMillion':_price(pricing.get('completion')),
                     'context':item.get('context_length')})
    rows.sort(key=lambda row:row['name'].casefold())
    with _LOCK:
        _CATALOG=rows
        _CATALOG_AT=time.monotonic()
    return rows


def _price(value):
    try:
        return float(value)*1_000_000
    except (ValueError, TypeError, OverflowError):
        return None


def status():
    with _LOCK:
        cfg=_read_config()
        model=cfg.get('model') or ''
        if not isinstance(model, str):
            model=''
        if model.startswith('openrouter/'):
            model=model[len('openrouter/'):]
        return {'ok':True,'configured':key_path().is_file() and bool(model), 'model':model,
                'provider':'OpenRouter', 'agent':'OpenCode Main',
                'permissions':'Permissões definidas na configuração do OpenCode; configurações existentes são preservadas.'}


def save(body):
    if not isinstance(body,dict):
        return {'ok':False,'message':'Envie um objeto JSON.'},400
    model=body.get('model')
    key=body.get('key') or ''
    if not isinstance(model,str) or not isinstance(key,str):
        return {'ok':False,'message':'Modelo e chave precisam ser textos.'},400
    key=key.strip()
    try:
        if not any(item['id']==model for item in models()):
            return {'ok':False,'message':'Escolha um modelo do catálogo com suporte a ferramentas.'},400
    except Exception:
        return {'ok':False,'message':'Não foi possível consultar o catálogo. Tente novamente.'},502
    with _LOCK:
        if not key:
            try:
                key=key_path().read_text().strip()
            except OSError:
                pass
        if not key or len(key)>1024 or any(c.isspace() for c in key) or any(ord(c)<33 or ord(c)>126 for c in key):
            return {'ok':False,'message':'Insira uma chave de API válida do OpenRouter.'},400
        try:
            _request('https://openrouter.ai/api/v1/key',key)
        except urllib.error.HTTPError as exc:
            if exc.code in (401,403):
                return {'ok':False,'message':'OpenRouter recusou a chave. Confira a chave e suas restrições.'},400
            return {'ok':False,'message':f'OpenRouter indisponível para validação (HTTP {exc.code}).'},502
        except Exception:
            return {'ok':False,'message':'Não foi possível validar a chave. Tente novamente.'},502
        try:
            cfg = _updated_config(_read_config(strict=True), model)
        except (OSError, ValueError):
            return {'ok':False,'message':'A configuração existente não pôde ser lida ou é inválida. Corrija opencode.json antes de salvar; nada foi alterado.'},409
        try:
            _save_private_pair(key, cfg)
        except _RecoveryError:
            return {'ok':False,'message':'Falha no armazenamento e na restauração. Não tente novamente: peça ao administrador para recuperar os arquivos privados .setup- antes de continuar.'},500
        except OSError:
            return {'ok':False,'message':'Falha ao salvar a configuração privada no servidor. Confira o armazenamento antes de tentar novamente.'},500
    return {'ok':True,'configured':True,'model':model,
            'message':'Chave validada e configuração salva. Abra o chat do OpenCode Main. Nenhuma geração foi feita neste teste.'},200
