"""Planeja o fallback. Nenhum método de rede ou disparo neste módulo."""
from datetime import datetime,timezone
from monitor import require

def atraso(stamp,agora):
    dt=datetime.strptime(stamp,'%Y-%m-%d %H:%M UTC').replace(tzinfo=timezone.utc)
    require(agora>=dt,'horário futuro')
    return (agora-dt).total_seconds()/60

def planejar(m,idade,runs,jobs,anterior=None):
    if idade is None:return 'CONSULTAR_HTML',None
    if idade<=90:return 'AVALIAR',None
    runs=[x for x in runs if x['workflow']=='Monitor '+m]
    if any(x['status'] in ('queued','in_progress') for x in runs):return 'AGUARDAR',None
    if not runs:return 'INCOMPLETA',None
    run=max(runs,key=lambda r:r['criado'])
    if anterior and (anterior['run']!=run['id'] or anterior['motivo']!='id_obsoleto' or anterior['tentativa']!=1):
        return 'INCOMPLETA',None
    atual=[j for j in jobs if j['run']==run['id'] and j['run_attempt']==run['run_attempt'] and j['name']=='atualizar']
    if len(atual)!=1 or anterior and atual[0]['id']==anterior['job']:return 'INCOMPLETA',None
    if atual[0]['status'] in ('queued','in_progress'):return 'AGUARDAR',None
    if atual[0]['status']!='completed':return 'INCOMPLETA',None
    return 'PROPOSTA_LOCAL',dict(run=run['id'],job=atual[0]['id'],tentativa=2 if anterior else 1)
