"""Triagem somente de leitura. Um parecer ausente deixa a análise aberta."""
import json,datetime as dt
from compacto import pack,PAIRS,digest,dump,require,INCOMPLETE
from historico import retomadas,windows,dynamic_windows,parse_bar,decisive_context,macro_resistance,recovery_context
from regras import rules
from contexto import late_levels
from operacao import atraso,planejar
from incidente import Incidente
from html.parser import HTMLParser

def examinar(m,raw,md,zonas,anterior=None):
    p=pack(m,raw,md,zonas)
    j=json.loads(raw)
    triagem={}
    for par,c in p['pares'].items():
        d,w=[j[k].get(par) or {'falha':'ausente'} for k in ('diario','semanal')]
        t=triagem[par]=dict(faltas=c['faltas'],ocorrencias=[],atrasados={},revisar=list(rules(par,{}))+['manutencao','estrutura_semanal','atrasados','invalidacao'],velas={})
        for key,b in [('D',d),('S',w)]:
            if key in c['faltas']:continue
            t['atrasados'][key]=late_levels(b,par,key)
            row=c[key]['velas'][0]
            t['velas'][key]=[row[0],digest(dump(row).encode())]
            old=(anterior or {}).get(par,{}).get(key)
            if old and (row[0]<old[0] or row[0]==old[0] and old!=t['velas'][key]):
                t.setdefault('revisao_de_fonte',[]).append(key)
        if 'D' in c['faltas']:continue
        if 'S' in c['faltas']:w={'falha':'indisponível'}
        try:
            bars=[parse_bar(d['candle_fechado_'+str(i)]) for i in [1,2,3]]
            def avaliar(data,ref,f):
                resultado=rules(par,f)
                t['ocorrencias'].append(dict(data=data,ref=ref,sim=[k for k,v in resultado.items() if v is True],abertas=[k for k,v in resultado.items() if v is None],fatos=f))
            for item in windows(par,d,w)+dynamic_windows(par,d,w):
                avaliar(item['data'],item['ref'],item['fatos'])
            f=decisive_context(par,d,w,bars[0],bars[1:])
            if par=='XMR/USD':f.update(macro_resistance(d,w,*bars[:2]))
            avaliar(bars[0]['data'],'fechamento',f)
            if d.get('vela_atual_em_formacao')=='sim':
                avaliar(d.get('candle_atual_data'),'intradiário',dict(recovery_context(d,w,None),deterioracao_entregue=None))
            for item in retomadas(par,d,w):
                if not any(x['data']==item['data'] and x['ref']==item['ref'] and item['sim'][0] in x['sim'] for x in t['ocorrencias']):
                    t['ocorrencias'].append(item)
                    t.setdefault('retomadas',[]).append(item['prova'])
        except (KeyError,ValueError,TypeError,IndexError,AttributeError) as ex:
            p['bloqueios'].append(par+' triagem '+str(ex))
    return p,triagem

class Relogio(HTMLParser):
    def __init__(self):
        super().__init__()
        self.horas=set()
    def handle_starttag(self,tag,attrs):
        if tag=='time' and dict(attrs).get('datetime'):self.horas.add(dict(attrs)['datetime'])

def observar(m,seq,agora,estado,stamp=None,html='',runs=(),jobs=(),renovado=None):
    i=Incidente()
    i.__dict__.update(estado)
    if i.last is not None and seq<=i.last:return dict(acao='REPETIDA',estado=estado)
    fonte='JSON' if stamp else None
    if not stamp and html:
        h=Relogio()
        h.feed(html)
        if len(h.horas)==1:
            try:
                stamp=dt.datetime.strptime(h.horas.pop(),'%Y-%m-%dT%H:%M:%SZ').strftime('%Y-%m-%d %H:%M UTC')
                fonte='HTML'
            except ValueError:pass
    age=atraso(stamp,agora) if stamp else None
    acao,job=planejar(m,age,runs,jobs)
    if renovado and age is not None and age>90 and atraso(renovado,agora)<=90:
        age=atraso(renovado,agora)
        acao,fonte='RELER_PACOTE','JSON'
    aviso=i.observe(seq,age,acao=='AGUARDAR',bool(fonte))
    return dict(estado=vars(i),acao=acao,fonte=fonte,idade=age,proposta=job,aviso=aviso)

def resumir(p,t):
    return dict(timestamp=p['timestamp'],bloqueios=p['bloqueios'],macro=[e['id'] for e in p['macro']],
        bytes=len(dump(p).encode()),estado=INCOMPLETE,etapa='PARECER_PENDENTE',pares={k:dict(faltas=v['faltas'],velas=v['velas'],revisao=v.get('revisao_de_fonte',[]),
        ocorrencias=len(v['ocorrencias']),categorias=sorted(set(x for o in v['ocorrencias'] for x in o['sim'])),atrasados=sum(map(len,v['atrasados'].values()))) for k,v in t.items()})
