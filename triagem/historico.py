"""Extração de evidências datadas para o replay offline. Sem conexões de rede."""
import json
from pathlib import Path
from functools import lru_cache
import math
import re
from decimal import Decimal
from datetime import datetime

from regras import rules, some

def number(value):
    if type(value) in (int,float) and math.isfinite(value):
        return float(value)
    return None

def parse_bar(line):
    if not isinstance(line,str) or not line.startswith("data="):
        raise ValueError("OHLC ausente")
    parts = dict(item.split("=",1) for item in line.split() if "=" in item)
    datetime.strptime(parts["data"], "%Y-%m-%d")
    for k in set(parts)-{"data","direcao"}:
        try:
            parts[k]=number(float(parts[k]))
        except ValueError:
            parts[k]=None
    if any(parts.get(k) is None for k in ("open","high","low","close")):
        raise ValueError("OHLC inválido")
    if not 0 < parts["low"] <= min(parts["open"],parts["close"]) <= max(parts["open"],parts["close"]) <= parts["high"]:
        raise ValueError("OHLC inconsistente")
    return parts

def compare(a,b,op):
    return op(a,b) if number(a) is not None and number(b) is not None else None

def dist(price,lo,hi):
    return max(lo-price,0,price-hi)

def weekly_damage(w):
    if not w or w.get("falha"):
        return None
    checks=[w.get("ema89_cruzamento_fechado")=="abaixo" if w.get("ema89_cruzamento_fechado") in ("abaixo","acima","nenhum") else None,
            compare(w.get("ultimo_fechamento_close"),w.get("ema89_fechada_atual"),lambda a,b:a<b),
            w.get("estrutura_tendencia")=="baixa" if w.get("estrutura_tendencia") not in (None,"--") else None,
            w.get("estrutura_ultimo_fundo")=="LL" if w.get("estrutura_ultimo_fundo") not in (None,"--") else None,
            compare(w.get("distancia_ema89_fechada_atr"),1,lambda a,b:a<b)]
    return some(*checks)

@lru_cache
def point_map(pair):
    monitor="XMR" if pair.startswith("XMR") else ("BTC" if pair=="BTC/USD" else "USD")
    path=Path(__file__).with_name("evidencias")/("niveis-"+monitor+".json")
    return json.loads(path.read_text())[pair]

def references(d,pair):
    manual=d["niveis_manuais"]
    if d.get("niveis_manuais_situacao")!="obsoleto":
        for b in manual["faixas"]:
            yield b["label"],b["inferior"],b["superior"]
        for k in manual:
            m=re.fullmatch(r"nivel_(\d+(?:_\d+)?)_estado",k)
            if m:
                key=k[:-7]
                spec=point_map(pair).get(key)
                if spec:
                    yield key,spec["valor"],spec["valor"]
    if "resistencia_macro_788_811_superior" in manual:
        yield "resistencia_macro",manual["resistencia_macro_788_811_inferior"],manual["resistencia_macro_788_811_superior"]

def context(pair,d,w,bar,prev,older,live):
    from operator import gt,lt,ge,le
    f={}
    for name,field,op in (("rsi_compra","rsi",ge),("rsi_venda","rsi",le),
                          ("rsi_deteriorando","rsi",lt),("di_mais_cai","di_plus",lt),
                          ("di_mais_reagiu","di_plus",gt),("di_menos_reage","di_minus",gt),
                          ("di_menos_parou","di_minus",le)):
        f[name]=compare(bar.get(field),prev.get(field),op)
    f["rsi_nao_deteriora"]=f["rsi_compra"]
    f["dmi_compra"]=some(compare(bar.get("di_plus"),prev.get("di_plus"),ge),
                         compare(bar.get("di_minus"),prev.get("di_minus"),lt))
    f["dmi_venda"]=some(f["di_mais_cai"],compare(bar.get("di_minus"),prev.get("di_minus"),ge))
    f["rsi_continua_caindo"]=None
    if all(number(b.get("rsi")) is not None for b in (bar,prev,older)):
        f["rsi_continua_caindo"]=bar["rsi"]<prev["rsi"]<older["rsi"]
    if all(number(b.get("di_minus")) is not None for b in (bar,prev,older)):
        b,p,o=[b["di_minus"] for b in (bar,prev,older)]
        if b-p>max(0,p-o):
            f["di_menos_acelera"]=True
    f["vela_em_formacao"]=live
    f["fechou_abaixo_ema"]=False if live else compare(bar["close"],bar.get("ema89"),lt)
    f["semanal_cedendo"]=weekly_damage(w)
    wt=None if w.get("falha") else w.get("estrutura_tendencia")
    # Concordância inequívoca em direção, estrutura e lado da média.
    wc,we=w.get("ultimo_fechamento_close"),w.get("ema89_fechada_atual")
    for side,trend,op in (("compra","alta",gt),("venda","baixa",lt)):
        if wt==trend and compare(wc,we,op) and compare(w.get("di_plus_fechado"),w.get("di_minus_fechado"),op):
            f["semanal_"+side]=True
    # Mercado em expansão: estrutura mista; a ausência de contradição
    # precisa de confirmação nos próprios fechamentos semanais.
    if wt=="lateral_expansao" and not w.get("falha"):
        if w.get("candle_fechado_2") and str(w["candle_fechado_2"]).startswith("data="):
            wb=parse_bar(w["candle_fechado_1"]); wp=parse_bar(w["candle_fechado_2"])
            for side,op in (("compra",gt),("venda",lt)):
                if (compare(wc,we,op) and compare(wb.get("di_plus"),wb.get("di_minus"),op)
                    and compare(wp.get("di_plus"),wp.get("di_minus"),op)
                    and compare(wb.get("rsi"),wp.get("rsi"),op)
                    and compare(wb["close"],wp["close"],op)):
                    f["semanal_"+side]=True
    if not live and prev:
        if bar["close"]>prev["high"]:
            f["recuperou_resistencia_distinta"]=True
        if bar["close"]<prev["low"]:
            f["perdeu_suporte_distinto"]=True
        if compare(bar.get("volume"),prev.get("volume"),gt) and pair!="USD/BRL":
            if bar["close"]>bar["open"] and bar["close"]>prev["close"]:
                f["volume_compra"]=True
            if bar["close"]<bar["open"] and bar["close"]<prev["close"]:
                f["volume_venda"]=True
    if pair=="XMR/USD":
        ceiling=d["niveis_manuais"].get("resistencia_macro_788_811_superior")
        if ceiling and (live or bar["close"]<=ceiling):
            f["fechou_acima_resistencia_macro_efetiva"]=False
    return f

def windows(pair,d,w):
    """Devolve ocorrências localizadas, antes da deduplicação e da prioridade."""
    if d.get("falha"):
        raise ValueError("falha diária: "+str(d["falha"]))
    bars=[parse_bar(d["candle_fechado_"+str(i)]) for i in (1,2,3)]
    if bars[0]["data"]!=d["ultimo_fechamento_data"] or not bars[0]["data"]>bars[1]["data"]>bars[2]["data"]:
        raise ValueError("datas de velas inconsistentes")
    atr=number(d["atr14"])
    if atr is None or atr<=0:
        raise ValueError("ATR indisponível")
    items=[(b,False,bars[:i],bars[i+1:]) for i,b in enumerate(bars)]
    if d.get("vela_atual_em_formacao")=="sim":
        live=dict(data=d.get("candle_atual_data"),
            **{k:d.get("candle_atual_"+k) for k in ("high","low","open")})
        live.update(close=d.get("preco_atual"),ema89=d.get("ema89"),
                    **{k:d.get(k+"_provisorio") for k in ("rsi","di_plus","di_minus","adx")})
        if all(number(live[k]) is not None for k in ("high","low","open","close")):
            items.insert(0,(live,True,[],bars))
    windows=[]
    for b,live,later,priors in items:
        prev,older=(priors+[{},{}])[:2]
        facts=context(pair,d,w,b,prev,older,live)
        # Correção sem vela nova não constitui ocorrência. Data e região acompanham a prova.
        for ref,lo,hi in references(d,pair):
            support=(b["open"]>=hi and b["low"]<=hi and b["close"]>hi
                     and all(x["close"]>=lo for x in later))
            sell=(b["open"]<=lo and b["high"]>=lo and b["close"]<lo
                  and all(x["close"]<=hi for x in later))
            if not support and not sell:
                continue
            extremum=b["low"] if support else b["high"]
            proximity=dist(b["close"],lo,hi) if live else min(dist(extremum,lo,hi),dist(b["close"],lo,hi))
            f=dict(facts,reacao_suporte=support,rejeicao_resistencia=sell,
                   relevancia_tatica=proximity/atr<1,relevancia_horizonte=proximity/atr<1)
            if live:
                f["fechou_claramente_acima_regiao"]=False
            if sell and b["high"]>hi and b["close"]<lo:
                f["falha_rompimento"]=True
            if live or not support:
                f.pop("volume_compra",None)
            if live or not sell:
                f.pop("volume_venda",None)
            # Não reconte a própria ruptura no grupo local se o preço anterior já era a referência.
            if prev and lo<=prev["high"]<=hi:
                f.pop("recuperou_resistencia_distinta",None)
            if prev and lo<=prev["low"]<=hi:
                f.pop("perdeu_suporte_distinto",None)
            windows.append(dict(data=b["data"],ref=ref,lado="suporte" if support else "resistência",
                                provisorio=live,preco_evento=extremum,fechamento=b["close"],
                                fatos=f,regras=rules(pair,f)))
    return windows

CANDIDATE=re.compile(r"([\d.]+)-([\d.]+) score=(\d+) toques=(\d+) \(([^)]+)\)")
def radar(d, all_candidates=None):
    raw=d["zonas_candidatas_a_faixa"]
    if raw=="nenhuma":
        return []
    atr=number(d.get("atr14"))
    if not atr or atr<0:
        raise ValueError("ATR do radar inválido")
    out=[]
    for token in raw.split(" | "):
        match=CANDIDATE.fullmatch(token)
        if not match:
            raise ValueError("formato do radar desconhecido")
        lower,upper=match[1],match[2]
        lo,hi=float(lower),float(upper)
        score,touches=int(match[3]),int(match[4])
        if lo>hi or score<70 or touches<5:
            raise ValueError("candidata fora dos mínimos")
        bands=d["niveis_manuais"]["faixas"]
        below=[b["superior"] for b in bands if b["superior"]<=lo]
        above=[b["inferior"] for b in bands if b["inferior"]>=hi]
        reason=None
        if hi-lo<=0.12*atr and score<80:
            reason="pivô único"
        elif below and above and min(above)-max(below)<atr:
            reason="vão entre faixas"
        matches=[]
        for zone in (d["zonas_automaticas"] if all_candidates is None else all_candidates):
            if zone["score"]!=score or zone["numero_toques"]!=touches:
                continue
            edges=zone["limites_estruturais"]
            if all(abs(Decimal(str(edges[k]))-Decimal(s))<=Decimal(1).scaleb(Decimal(s).as_tuple().exponent)/2
                   for k,s in (("inferior",lower),("superior",upper))):
                matches.append(zone["id"])
        out.append(dict(inferior=lo,superior=hi,score=score,toques=touches,
                        filtro=reason,id=matches[0] if len(matches)==1 else None))
    return out

def decisive_context(pair,d,w,b,previous):
    """Critérios decidíveis no fechamento mais recente, incluindo âncoras do par.
    Uma configuração ausente/fora de época deixa o critério em aberto.
    """
    f=context(pair,d,w,b,previous[0],previous[1],False)
    f["relevancia_tatica"]=None
    atr=number(d.get("atr14"))
    refs=list(references(d,pair))
    we=number(w.get("ema89_fechada_atual")) if not w.get("falha") else None
    if we:
        refs.append(("ema89_semanal",we,we))
    if atr and any(dist(b["close"],lo,hi)<atr for _,lo,hi in refs):
        f["relevancia_tatica"]=True
    f["relevancia_horizonte"]=some(f["relevancia_tatica"],f["semanal_cedendo"])
    from contexto import evidence_at_close
    extra=evidence_at_close(d,b)
    if extra.get("divergencia_compra"):
        f["rsi_compra"]=True
    if extra.get("divergencia_venda"):
        f["rsi_venda"]=True
        f["divergencia_bearish"]=True
    trend=d.get("estrutura_tendencia")
    if trend not in (None,"--","indefinida"):
        f["estrutura_alta_preservada"]=trend=="alta"
        if trend=="alta":
            f["estrutura_preservada"]=True
    events=d.get("estrutura_eventos",[])
    if set(events)&{"perda_estrutura_alta_novo_LL","topo_mais_baixo_apos_HH"}:
        f["deterioracao_estrutural"]=True
        f["estrutura_reacao_vendedora"]=True
    if "novo_HL_apos_fundo_mais_baixo" in events:
        f["estrutura_reacao_compradora"]=True
    p,m,a=b.get("di_plus"),b.get("di_minus"),b.get("adx")
    p0,m0,a0=[previous[0].get(k) for k in ("di_plus","di_minus","adx")]
    if all(number(v) is not None for v in (p,m,a,p0,m0,a0)):
        if p>m and p>=p0 and m<=m0 and a>=a0:
            f.update(di_mais_saudavel=True,di_menos_compativel=True,dmi_compativel_compra=True,
                     adx_compativel=True)
            if "di_plus_dominante" in d.get("confluencia_entrada",[]) and p0>m0:
                f["di_mais_dominante_claro"]=True
        # ADX_FORTE=25 é a classificação publicada em forcaTendencia() nos três
        # geradores. Compra requer direção e estrutura além da força persistente.
        if p>p0 and m<m0 and p0>m0 and "di_plus_dominante" in d.get("confluencia_entrada",[]):
            f.update(di_mais_dominante_claro=True,di_mais_saudavel=True,di_menos_compativel=True,
                     dmi_compativel_compra=True)
            if a>=25 and a0>=25 and f.get("estrutura_alta_preservada"):
                f["adx_compativel"]=True
        if p<=m:
            f["di_mais_dominante_claro"]=False
        if m>p and m>m0 and p<p0 and a>=a0 and f["rsi_deteriorando"]:
            f["forca_insuficiente"]=True
            f["dmi_enfraquece_claro"]=True
    points=point_map(pair)
    for name,lo,hi in refs:
        if name not in points:
            continue
        # Faixa que contém a âncora e zonas operacionais confluentes publicadas.
        edges=[(bl,bh) for _,bl,bh in refs if bl<=lo<=bh]
        edges.extend((z["limites_operacionais"]["inferior"],z["limites_operacionais"]["superior"])
                     for block in (d,w) if not block.get("falha")
                     for z in block.get("zonas_automaticas",[]) if z.get("confluencia_nivel_manual")
                     and z["limites_operacionais"]["inferior"]<=lo<=z["limites_operacionais"]["superior"])
        low=min(x for x,_ in edges)
        high=max(x for _,x in edges)
        if points[name]["papel"]=="resistencia":
            if b["close"]<=high:
                f["fechou_claramente_acima_regiao"]=False
            elif min(b["open"],b["close"])>high and d.get(name+"_direcao")=="alta" and (d.get(name+"_estado") in ("rompido","reteste_confirmado","recuperado") or
                "rompimento_confirmado_"+name[6:] in d.get("alertas_tecnicos",[])):
                f["fechou_claramente_acima_regiao"]=True
            if "rompimento_falhou_"+name[6:] in d.get("niveis_mudancas_nesta_vela",[]) and d.get(name+"_direcao")=="alta":
                f["falha_rompimento"]=True
                if dist(b["high"],low,high)<atr:
                    f["relevancia_tatica"]=True
        elif (max(b["open"],b["close"])<low and
              "rompido_"+name[6:] in d.get("niveis_mudancas_nesta_vela",[]) and d.get(name+"_direcao")=="baixa"):
            f["perda_suporte_importante"]=True
    if f.get("deterioracao_estrutural") and f.get("perda_suporte_importante") and f.get("semanal_venda"):
        f["justifica_reduzir"]=True
    if pair=="XMR/USD":
        f.update(macro_resistance(d,w,b,previous[0]))
        if f.get("defesa_macro_real") and f.get("rsi_nao_deteriora") and f.get("di_mais_saudavel"):
            f["confluencia_tecnica"]=True
    if f.get("rsi_continua_caindo") and f.get("dmi_enfraquece_claro"):
        f["rsi_enfraquece_claro"]=True
    return f

def macro_resistance(d,w,b,prev):
    """XMR/USD. Fechamento acima de todas as resistências publicadas cobre inclusive a mais alta.
    Se o resultado depender de classificar uma zona intermediária, preserve a dúvida."""
    manual=d["niveis_manuais"]
    ceiling=number(manual.get("resistencia_macro_788_811_superior"))
    floor=number(manual.get("resistencia_macro_788_811_inferior"))
    if not ceiling or not floor:return {}
    if w.get("falha"):return {}
    f={}
    zones=[z for block in (d,w) for z in block.get("zonas_automaticas",[])
           if z.get("tipo_confirmado")=="resistencia" and z.get("status")=="ativa"]
    highest=max([ceiling]+[z["limites_operacionais"]["superior"] for z in zones])
    if b["close"]<=ceiling:f["fechou_acima_resistencia_macro_efetiva"]=False
    if min(b["open"],b["close"])>highest:f["fechou_acima_resistencia_macro_efetiva"]=True
    if prev and min(prev["close"],prev["open"])>highest:
        f["rompimento_macro_anterior"]=True
        if floor<=b["low"]<=ceiling and b["close"]>ceiling:
            f["defesa_macro_real"]=True
    return f

def recovery_context(d,w,delivered_id,prev_report=None):
    """Fatos intradiários só para uma deterioração previamente entregue pelo consumidor."""
    live=d.get("vela_atual_em_formacao")=="sim"
    f={"deterioracao_entregue":bool(delivered_id),"vela_em_formacao":live}
    if not live or not delivered_id or d.get("falha"):return f
    bar=parse_bar(d["candle_fechado_1"])
    close,now,ema=bar["close"],number(d.get("preco_atual")),number(d.get("ema89"))
    if not now:return f
    if ema and number(bar.get("ema89")) and close<bar["ema89"] and now>ema:
        f["recuperou_suporte_ou_ema"]=True
    for key,field,op in (("rsi_compra","rsi",lambda a,b:a>=b),("di_menos_parou","di_minus",lambda a,b:a<=b),
                         ("di_mais_reagiu","di_plus",lambda a,b:a>b)):
        f[key]=compare(d.get(field+"_provisorio"),bar.get(field),op)
    if prev_report and prev_report.get("candle_atual_data")==d.get("candle_atual_data"):
        before=prev_report.get("divergencia_rsi_provisoria")
        after=d.get("divergencia_rsi_provisoria")
        if isinstance(before,list) and isinstance(after,list):
            f["divergencia_sumiu"]=any("bearish" in s for s in before) and not any("bearish" in s for s in after)
    return f

def dynamic_windows(pair,d,w):
    """Reações na média da própria vela ou em zona ancorada em referência publicada.
    A confluência com uma referência elegível permite provar a localização sem
    inventar o corte numérico de 'score alto' do prompt."""
    if d.get("falha"):return []
    bars=[parse_bar(d[f"candle_fechado_{i}"]) for i in (1,2,3)]
    manual=list(references(d,pair))
    if not w.get("falha") and number(w.get("ema89_fechada_atual")):
        ema=w["ema89_fechada_atual"]
        manual.append(("ema89_semanal",ema,ema))
    observations=[]
    for i,bar in enumerate(bars):
        prev,older=(bars[i+1:]+[{},{}])[:2]
        f=context(pair,d,w,bar,prev,older,False)
        sources=[]
        if number(bar.get("ema89")):sources.append(("ema89_diaria",bar["ema89"],bar["ema89"],None))
        for block in (d,w):
            if block.get("falha"):continue
            for zone in block.get("zonas_automaticas",[]):
                if zone.get("status")!="ativa" or not zone.get("numero_rejeicoes"):continue
                edges=zone["limites_operacionais"]
                # Para uma zona, exija toque datado na própria vela. O OHLC
                # de outra data dentro dos limites atuais não comprova o toque.
                stamp=number(zone.get("ultimo_toque"))
                from datetime import timezone
                if stamp is None or datetime.fromtimestamp(stamp,timezone.utc).date().isoformat()!=bar["data"]:continue
                sources.append((zone["id"],edges["inferior"],edges["superior"],zone.get("tipo_confirmado")))
        for ref,lo,hi,side in sources:
            buy=side in (None,"suporte") and bar["open"]>=hi and bar["low"]<=hi and bar["close"]>hi
            sell=side in (None,"resistencia") and bar["open"]<=lo and bar["high"]>=lo and bar["close"]<lo
            if not(buy or sell):continue
            invalid=False
            for later in bars[:i]:
                threshold=later.get("ema89") if ref=="ema89_diaria" else (lo if buy else hi)
                if number(threshold) is None or (buy and later["close"]<threshold) or (sell and later["close"]>threshold):
                    invalid=True;break
            if invalid:continue
            extreme=bar["low"] if buy else bar["high"]
            locations=[key for key,l,h in manual if min(dist(extreme,l,h),dist(bar["close"],l,h))<d["atr14"]]
            x=dict(f,reacao_suporte=buy,rejeicao_resistencia=sell,relevancia_tatica=True if locations else None)
            obs=dict(ref=ref,data=bar["data"],provisorio=False,lado="suporte" if buy else "resistência",
                     preco_evento=extreme,fechamento=bar["close"],referencias_elegiveis=locations,
                     fatos=x,regras=rules(pair,x))
            observations.append(obs)
    return observations

def retomadas(pair,d,w):
    """Pré-seleção para revisão. Relevância da zona e materialidade ficam no parecer."""
    if d.get('falha'):return []
    bars=[parse_bar(d[f'candle_fechado_{i}']) for i in (1,2,3)]
    items=[(b,False,bars[:i],bars[i+1:]) for i,b in enumerate(bars)]
    if d.get('vela_atual_em_formacao')=='sim':
        b=dict(data=d.get('candle_atual_data'),close=d.get('preco_atual'),
            **{k:d.get('candle_atual_'+k) for k in ('open','high','low')},
            **{k:d.get(k+'_provisorio') for k in ('rsi','di_plus','di_minus','adx')})
        if not b['data'] or b['data']<=bars[0]['data'] or any(number(b[k]) is None for k in ('open','high','low','close')) or not b['low']<=min(b['open'],b['close'])<=max(b['open'],b['close'])<=b['high']:
            raise ValueError('OHLC provisório incompleto')
        items.insert(0,(b,True,[],bars))
    refs=[(key,l,h,'manual') for key,l,h in references(d,pair) if l<h and key!='resistencia_macro']
    for tf,block in [('D',d),('S',w)]:
        if block.get('falha'):continue
        for z in block.get('zonas_automaticas',[]):
            if z['status']!='ativa' or z.get('tipo_confirmado')!='suporte':continue
            lim=z['limites_operacionais']
            refs.append((z['id'],lim['inferior'],lim['superior'],tf))
    out=[]
    for b,live,later,prior in items:
        if not prior:continue
        for key,l,h,tf in refs:
            # Varrida e retorno efetivo. Toque isolado não qualifica.
            if not (b['low']<l<b['close'] and b['open']>=l):continue
            if any(x['close']<l for x in later):continue
            if not dist(b['close'],l,h)<d['atr14']:continue
            from operator import ge,lt
            prev=prior[0]
            f=dict(reacao_suporte=True,relevancia_tatica=True,
                rsi_compra=compare(b['rsi'],prev['rsi'],ge),
                dmi_compra=some(compare(b['di_plus'],prev['di_plus'],ge),compare(b['di_minus'],prev['di_minus'],lt)))
            name='troca_agressiva' if pair=='XMR/BTC' else 'entrada_agressiva'
            if rules(pair,f)[name] is not True:continue
            out.append(dict(data=b['data'],ref=key,sim=[name],abertas=[],fatos=f,prova=dict(
                data=b['data'],ref=key,origem=tf,limites=[l,h],provisoria=live,minima=b['low'],retorno=b['close'],
                rsi=[prev['rsi'],b['rsi']],di_negativo=[prev['di_minus'],b['di_minus']],di_positivo=[prev['di_plus'],b['di_plus']])))
    return out
