"""Independent OpenCode agent management for the community UI. AGPL-3.0-or-later."""
import json
import re
import threading
from pathlib import Path
from providers.opencode import OpenCodeProvider

_LOCK = threading.RLock()


def provider(cfg):
    c = cfg.get('openCode') or cfg.get('opencode') or {}
    return OpenCodeProvider(home_path=c.get('homePath'), binary=c.get('binary'),
        workspace_root=c.get('workspaceRoot'), main_workspace=c.get('mainWorkspace'),
        enabled=c.get('enabled',False), model=c.get('model') or '',
        include_main=c.get('includeMain',True), include_agents=c.get('includeAgents',True),
        register_agents=c.get('registerAgents',True))


def listing(cfg):
    p = provider(cfg)
    rows=[]
    for row in p.discover_agents():
        managed=row.get('source')=='managed-workspace'
        meta={}
        if managed:
            try:
                meta=json.loads((Path(row['workspace'])/'opencode-agent.json').read_text())
            except (OSError,ValueError):
                managed=False
        rows.append({'profile':row['profile'],'name':row['name'],'role':row['role'],
            'model':row.get('model') or '', 'emoji':row.get('emoji') or '⚡',
            'instructions':str(meta.get('prompt') or '') if managed else '',
            'editable':managed,'source':row.get('source')})
    return {'ok':True,'available':p.is_available(),'agents':rows}


def mutate(cfg,body):
    if not isinstance(body,dict):
        return {'ok':False,'message':'Envie um objeto JSON.'},400
    action=body.get('action')
    profile=body.get('profile')
    name=body.get('name')
    role=body.get('role')
    instructions=body.get('instructions') or ''
    model=body.get('model') or ''
    emoji=body.get('emoji') or '🤖'
    if action not in ('create','update'):
        return {'ok':False,'message':'Ação inválida.'},400
    if not isinstance(profile,str) or not re.fullmatch(r'[a-z][a-z0-9-]{1,47}',profile) or profile=='main':
        return {'ok':False,'message':'ID inválido. Use 2–48 letras minúsculas, números ou hífens; não use main.'},400
    for value,limit in ((name,80),(role,200),(instructions,12000),(model,200),(emoji,16)):
        if not isinstance(value,str) or len(value)>limit:
            return {'ok':False,'message':'Preencha os campos respeitando os limites.'},400
    if not name.strip() or not role.strip():
        return {'ok':False,'message':'Nome e função são obrigatórios.'},400
    if model:
        if not model.startswith('openrouter/') or not re.fullmatch(r'[a-zA-Z0-9_./:+-]+',model):
            return {'ok':False,'message':'Use um ID de modelo OpenRouter válido, ou herde o padrão.'},400
        # No arbitrary model IDs: validate against the same tool-capable live catalog.
        import community_openrouter
        try:
            if model[len('openrouter/'):] not in {m['id'] for m in community_openrouter.models()}:
                return {'ok':False,'message':'Modelo não consta no catálogo com suporte a ferramentas.'},400
        except Exception:
            return {'ok':False,'message':'Catálogo indisponível. Tente novamente ou use o modelo padrão.'},502
    p=provider(cfg)
    if not p.is_available():
        return {'ok':False,'message':'OpenCode não está habilitado ou instalado neste servidor.'},503
    with _LOCK:
        if action=='create':
            result=p.create_agent(name=name.strip(),role=role.strip(),profile=profile,
                prompt=instructions,model=model,emoji=emoji)
        else:
            if not any(r['profile']==profile and r['editable'] for r in listing(cfg)['agents']):
                return {'ok':False,'message':'Somente agentes gerenciados podem ser editados aqui.'},404
            result=p.update_profile(profile,{'name':name.strip(),'role':role.strip(),
                'instructions':instructions,'model':model,'emoji':emoji})
    if not result.get('ok'):
        return {'ok':False,'message':str(result.get('error') or 'Não foi possível salvar o agente.')},409
    return {'ok':True,'profile':profile,'message':'Agente criado. Volte ao escritório e recarregue para atualizar a lista.' if action=='create' else 'Configuração do agente salva. Use uma nova conversa para aplicar as instruções.'},200
