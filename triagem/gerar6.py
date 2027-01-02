"""Entrada do produtor v6 em cópia de homologação."""
from pathlib import Path
from compacto import objective,dump,require,PAIRS
from observacao import examinar
import sys,json
def produzir(m,raw,md,zs):
    p,ts=examinar(m,raw,md,zs)
    j=json.loads(raw)
    for pair,t in ts.items():
        c=p['pares'][pair]
        if c['faltas']==['S']:
            try:c['objetivo']=objective(pair,j['diario'][pair],{'falha':'sem semanal'},zs.get(pair))
            except (KeyError,ValueError,TypeError,IndexError):p['bloqueios'].append(pair+' diário inválido')
        c['triagem']={'atrasados':t['atrasados'],'categorias':t['revisar'],'ocorrencias':[
            [o['data'],o['ref'],o['sim'],o['abertas']] for o in t['ocorrencias']]}
        if t.get('retomadas'):c['triagem']['retomadas']=t['retomadas']
    return p
def gerar(m):
    docs=Path('docs')
    dest=docs/'candidatos-v5.json'
    dest.unlink(missing_ok=True)
    raw=(docs/'relatorio.json').read_bytes()
    state=json.loads((docs/'estado.json').read_bytes())
    zones={p:state['zonas'].get(('usdt' if p=='USDT/BRL' else 'btc' if p=='XMR/BTC' else 'usd')+'|diario') for p in PAIRS[m]}
    p=produzir(m,raw,Path(f'PROMPT_{m}_TECHNICAL_WATCH.md').read_bytes(),zones)
    require(state['em'].startswith(p['timestamp'][:16].replace(' ','T')),'estado')
    require('versão do prompt divergente' not in p['bloqueios'],'prompt')
    tmp=dest.with_suffix('.tmp')
    tmp.write_text(dump(p),encoding='utf8')
    tmp.replace(dest)
if __name__=='__main__':gerar(sys.argv[1])
