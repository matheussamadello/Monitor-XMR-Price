"""Sub-regras dos prompts para nível atrasado, prêmio e contexto da vela."""
import re
from datetime import date
from historico import number

def late_levels(block,pair,tf):
    """Mudanças de nível históricas ainda materiais. A categoria continua obrigatória."""
    if block.get("falha"):return []
    out=[]
    for token in block.get("niveis_mudancas_atrasadas",[]):
        match=re.fullmatch(r"(rompimento_falhou|reteste_confirmado|em_reteste|rompido|recuperado)_([\d_]+)@(\d{4}-\d{2}-\d{2})",token)
        if not match:
            raise ValueError("mudança atrasada não reconhecida: "+token)
        typ,level,day=match.groups()
        date.fromisoformat(day)
        key="nivel_"+level
        if block.get(key+"_estado")!=typ:continue
        history=block.get(key+"_historico","").split()
        if any(item.rsplit("@",1)[-1]>day for item in history if "@" in item):
            continue
        out.append(dict(id="|".join([pair,tf,day,key,typ]),dia=day,nivel=key,tipo=typ))
    return out

def premium(report,action):
    if action not in ("dolarizar","desdolarizar"):return None
    t=report.get("trilho_execucao") or {}
    if t.get("trilho_disponivel")!="sim" or t.get("trilho_premio_comparavel")!="sim":return None
    premium=number(t.get("trilho_premio_pct"))
    if premium is None:return None
    code=t.get("trilho_premio_classificacao")
    effect={"caro":{"dolarizar":"encarece","desdolarizar":"favorece"},
            "barato":{"dolarizar":"favorece","desdolarizar":"reduz a vantagem"}}.get(code,{})
    return {"premio_pct":premium,"classificacao":code,"efeito_no_custo":effect.get(action),
            "decisao_tecnica":action}

def evidence_at_close(d,b):
    """Um padrão/divergência sozinhos não criam uma categoria de mensagem."""
    if d.get("falha") or b["data"]!=d["ultimo_fechamento_data"]:return {}
    out={"padroes":d.get("padrao_candles",[]),"divergencias":d.get("divergencia_rsi",[])}
    for side,typ in (("compra","bullish"),("venda","bearish")):
        if any(item.startswith(typ+"_") and item.endswith("_confirmada") for item in out["divergencias"]):
            out["divergencia_"+side]=True
    return out

def review_levels(history):
    """Sequência de fechamentos de um único par e timeframe, do mais antigo ao mais recente."""
    states={}
    for block in history:
        if block.get("falha"):states.clear();continue
        day=block.get("ultimo_fechamento_data")
        if day and day not in states:states[day]=block.get("niveis_manuais_situacao")
    ordered=list(states.items())
    if not ordered:return None
    if ordered[-1][1]!="obsoleto":return False
    if len(ordered)>1 and ordered[-2][1]=="obsoleto":return True
    return None
