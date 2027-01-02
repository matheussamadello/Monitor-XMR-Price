"""Condições suficientes documentadas. A ausência da evidência continua em aberto."""
from historico import parse_bar,number
from regras import rules

def precheck(pair,d,o):
    bars=[parse_bar(d[f"candle_fechado_{i}"]) for i in (1,2,3)]
    candidates=[]
    for i,b in enumerate(bars[:2]):
        prior=bars[i+1]
        fields=("rsi","di_plus","di_minus","adx")
        if not all(number(c.get(k)) is not None for c in (b,prior) for k in fields):continue
        r,plus,minus,adx=[round(b[k]-prior[k],6) for k in fields]
        # Variações são fatos. Divergências, aceleração e materialidade têm avaliação própria.
        proofs={"rsi_compra":r>=0,"rsi_venda":r<=0,"dmi_compra":plus>=0 or minus<0,
                "dmi_venda":minus>=0 or plus<0,"rsi_deteriorando":r<0,
                "di_mais_cai":plus<0,"di_menos_reage":minus>0}
        for day,side,lo,hi in o["testes_fechados_validos"]:
            if day!=b["data"]:continue
            buy=side=="suporte"
            reaction=b["open"]>=hi if buy else b["open"]<=lo
            if not reaction:continue
            f={k:True for k,v in proofs.items() if v}
            f.update(reacao_suporte=buy,rejeicao_resistencia=not buy,relevancia_tatica=True,
                     falha_rompimento=not buy and b["high"]>hi)
            possible=[k for k,v in rules(pair,f).items() if v is True]
            if possible:
                candidates.append([day,side,lo,hi,possible])
    return candidates
