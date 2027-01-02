"""Projeção pública somente de evidências técnicas. O livro de entrega fica fora do repositório."""
import argparse
import hashlib
import json
import math
from pathlib import Path
from datetime import datetime
from indicadores import precheck
from roteiro import checklist
from monitor import PAIRS, extract, require, INCOMPLETE
from historico import parse_bar, weekly_damage, radar, dist, point_map

def dump(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",",":"), sort_keys=True)

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def prompt_id(raw):
    return hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()

def numeric(x):
    return type(x) in (float,int) and math.isfinite(x)

def select(obj,names):
    return {k:obj[k] for k in names.split() if k in obj and obj[k] not in (None,[],{},'--','nenhuma','nenhum')}

def projection(d):
    if d.get("falha"):
        return {"falha":str(d["falha"])[:160]}
    require(all(numeric(d.get(k)) and d[k]>0 for k in ("atr14","ultimo_fechamento_close","ema89_fechada_atual","preco_atual")),"preço, ATR ou EMA indisponível")
    bars=[parse_bar(d[f"candle_fechado_{i}"]) for i in (1,2,3)]
    require(bars[0]["data"]==d["ultimo_fechamento_data"]>bars[1]["data"]>bars[2]["data"],"datas incompatíveis")
    require(bars[0]["close"]==d["ultimo_fechamento_close"],"fechamento incompatível")
    out=select(d,"""atr14 preco_atual ema89 ema89_fechada_atual ema89_cruzamento_fechado distancia_ema89_fechada_atr
        estrutura_preco estrutura_tendencia estrutura_eventos niveis_mudancas_nesta_vela niveis_mudancas_atrasadas
        divergencia_rsi divergencia_rsi_provisoria padrao_candles padrao_em_formacao padroes_enfraquecimento
        niveis_manuais_situacao niveis_manuais_alinhamento niveis_manuais_faixas_sem_zona
        volume_referencia volume_classificacao volume_tendencia_3_fechadas dados_avisos vela_atual_em_formacao
        rsi_fechado di_plus_fechado di_minus_fechado adx_fechado rsi_length ema89_semanal_estado ema89_semanal_direcao""")
    for k,v in d.items():
        if k.startswith(("estrutura_","divergencia_","padrao_","ema89_semanal_","candle_atual_","niveis_manuais_","volume_")) or k in ("eventos","eventos_semanal","dados_avisos","mediana_corpo_20","contexto_antes_do_trio","tres_soldados_diagnostico","ema89_fechada_anterior","zonas_candidatas_a_faixa","alertas_tecnicos","riscos_tecnicos","deterioracao_tendencia","confluencia_entrada","confluencia_pullback"):
            out[k]=v
    out["historico_niveis"]={k:v for k,v in d.items() if k.startswith("nivel_") and k.endswith("_historico")}
    out["velas"]=[[b.get(k) for k in COLS] for b in bars]
    if d.get("vela_atual_em_formacao")=="sim":
        out["provisorio"]=select(d,"candle_atual_data candle_atual_open candle_atual_high candle_atual_low rsi_provisorio di_plus_provisorio di_minus_provisorio adx_provisorio")
    out["zonas"]=[[z.get(k) for k in ZCOLS] for z in d.get("zonas_automaticas",[])]
    out["contexto_niveis"]=[a for a in d.get("alertas_tecnicos",[]) if a.startswith(("perda_suporte","rompimento_confirmado","reteste_"))]
    return out

COLS="data open high low close ema89 rsi di_plus di_minus adx volume".split()
ZCOLS="id tipo_confirmado status limites_operacionais limites_estruturais score numero_toques numero_rejeicoes ultimo_toque role_reversal timeframes_confirmando estado_atual centro forca_reacao_atr ultimo_role_reversal_em cruzamento_confirmado confluencia_manual_qualquer membros penalidades".split()

def objective(pair,d,w,zones):
    manual=d["niveis_manuais"]
    bands=[[b["inferior"],b["superior"]] for b in manual["faixas"]]
    points={k:v for k,v in point_map(pair).items() if k+"_estado" in manual}
    missing=[k for k in manual if k.startswith("nivel_") and k.endswith("_estado") and k[:-7] not in points]
    refs=bands+[[v["valor"]]*2 for v in points.values()]
    if pair=="XMR/USD":
        refs.append([manual["resistencia_macro_788_811_inferior"],manual["resistencia_macro_788_811_superior"]])
    if d.get("niveis_manuais_situacao")=="obsoleto":
        refs=[]
    if not w.get("falha"):
        refs.append([w["ema89_fechada_atual"]]*2)
    bars=[parse_bar(d[f"candle_fechado_{i}"]) for i in (1,2,3)]
    # Conservar ambos os lados e a data original, sem classificar a materialidade.
    tests=[]
    for i,b in enumerate(bars):
        for lo,hi in refs:
            for side in ("suporte","resistencia"):
                buy=side=="suporte"
                price=b["low" if buy else "high"]
                if not (b["low"]<=hi and b["high"]>=lo):continue
                if not (b["close"]>hi if buy else b["close"]<lo):continue
                invalid=any(x["close"]<lo if buy else x["close"]>hi for x in bars[:i])
                if invalid:continue
                if min(dist(price,lo,hi),dist(b["close"],lo,hi))<d["atr14"]:
                    tests.append([b["data"],side,lo,hi])
    rows=radar(d,zones)
    weekly=weekly_damage(w)
    result=dict(faixas=bands,pontos=points,niveis_sem_mapa=missing,
        estados={k:v for k,v in manual.items() if k!="faixas"},
        testes_fechados_validos=tests,referencias_atuais_menos_1atr=[b for b in refs if dist(d["preco_atual"],*b)<d["atr14"]],
        radar=rows,abaixo_ema_diaria=bars[0]["close"]<d["ema89_fechada_atual"],
        semanal_cedendo_para_ema=weekly,volume_permitido=pair!="USD/BRL")
    if pair=="XMR/USD":
        result["acima_teto_manual"]=bars[0]["close"]>manual["resistencia_macro_788_811_superior"]
    result["comparacoes_diarias"]={k:[b.get(k) for b in bars] for k in ("close","ema89","rsi","di_plus","di_minus","adx","volume")}
    result["cruzamento_ema"]=d.get("ema89_cruzamento_fechado")
    result["referencias_manuais_obsoletas"]=d.get("niveis_manuais_situacao")=="obsoleto"
    return result

def pack(m,raw,md,zone_map=None):
    j=json.loads(raw)
    timestamp=j["timestamp"]
    require(datetime.strptime(timestamp,"%Y-%m-%d %H:%M UTC").strftime("%Y-%m-%d %H:%M UTC")==timestamp==j["cabecalho"]["timestamp"],"timestamp inconsistente")
    profile=json.loads(Path(__file__).with_name("perfis.json").read_text())[m]
    errors=[]
    if prompt_id(md)!=profile["prompt_blob"]:errors.append("versão do prompt divergente")
    result=dict(versao=5,monitor=m,timestamp=timestamp,relatorio_sha256=digest(raw),prompt_blob=prompt_id(md),
                colunas_velas=COLS,colunas_zonas=ZCOLS,pares={},macro=[],bloqueios=errors,
                etapa="revisão necessária",estado=INCOMPLETE)
    result["fonte"]=j["cabecalho"].get("fonte")
    if m=="USD":
        result["trilho"]=select(j.get("trilho_execucao",{}),"trilho_disponivel trilho_premio_comparavel trilho_premio_pct trilho_premio_classificacao trilho_premio_defasagem_dias")
        t=result["trilho"]
        if t.get("trilho_premio_comparavel")!="sim" or t.get("trilho_disponivel")!="sim":
            t.pop("trilho_premio_pct",None)
            t.pop("trilho_premio_classificacao",None)
    for p in PAIRS[m]:
        def block(tf):
            b=j[tf].get(p)
            return b if isinstance(b,dict) and b else {"falha":"bloco ausente"}
        d,w=block("diario"),block("semanal")
        obj=result["pares"][p]={}
        for tf,block in (("D",d),("S",w)):
            try:
                obj[tf]=projection(block)
                if block.get("falha"):errors.append(p+" "+tf+" falha de fonte")
            except (ValueError,KeyError,TypeError) as e:
                errors.append(p+" "+tf+" "+str(e))
        if not w.get("falha") and "S" in obj:
            try:
                # Reutilizar a validação semanal v2, isolando cada par válido.
                result["macro"].extend(extract(m,dict(j,diario={p:d}),pairs=(p,))[1])
            except (ValueError,KeyError,TypeError) as e:errors.append(p+" "+str(e))
        if not d.get("falha") and "D" in obj and "S" in obj:
            try:
                obj["objetivo"]=o=objective(p,d,w,(zone_map or {}).get(p))
                obj["pre_candidatos_a_revisar"]=precheck(p,d,o)
                obj["revisao"]=checklist(p,o)
                if o["niveis_sem_mapa"]:errors.append(p+" ponto sem mapa")
                if any(not z["id"] and not z["filtro"] for z in o["radar"]):errors.append(p+" zona sem ID comprovado")
                if p=="USD/BRL" and timestamp>="2026-11-22" and w.get("ultimo_fechamento_data","")<"2026-11-30":
                    o["bloqueio_correcao_semanal"]=True
            except (KeyError,ValueError,TypeError,IndexError,AttributeError) as e:
                errors.append(p+" D "+str(e))
        obj["faltas"]=[k for k in ("D","S") if k not in obj or obj[k].get("falha")]
    return result

def generate(root,m):
    docs=root/"docs"
    target=docs/"candidatos-v5.json"
    try:
        raw=(docs/"relatorio.json").read_bytes()
        state=json.loads((docs/"estado.json").read_bytes())
        zones={p:state["zonas"].get(("usdt" if p=="USDT/BRL" else "btc" if p=="XMR/BTC" else "usd")+"|diario") for p in PAIRS[m]}
        out=pack(m,raw,(root/f"PROMPT_{m}_TECHNICAL_WATCH.md").read_bytes(),zones)
        if not state.get("em","").startswith(out["timestamp"][:16].replace(" ","T")):
            out["bloqueios"].append("estado e relatório sem correspondência de horário")
        encoded=dump(out)
    except Exception as e:
        encoded=dump(dict(versao=5,monitor=m,estado=INCOMPLETE,bloqueios=[type(e).__name__]))
    tmp=target.with_suffix(".tmp")
    tmp.write_text(encoded,encoding="utf8")
    tmp.replace(target)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("monitor",choices=PAIRS)
    generate(Path.cwd(),parser.parse_args().monitor)
