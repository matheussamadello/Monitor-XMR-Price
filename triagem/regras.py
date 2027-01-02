"""Decisão por ocorrência. None representa um critério ainda sem evidência.
Os fatos qualitativos pertencem à ocorrência e podem ser auditados separadamente.
"""
from collections.abc import Mapping

TITLES = {
    "entrada_agressiva": "JANELA AGRESSIVA DE ENTRADA PARCIAL — SUPORTE RELEVANTE EM TESTE",
    "troca_agressiva": "JANELA AGRESSIVA DE TROCA PARCIAL — SUPORTE RELEVANTE EM TESTE",
    "pullback": "PULLBACK PERDENDO FORÇA — POSSÍVEL JANELA DE ENTRADA PARCIAL",
    "entrada_confirmada": "CONFIGURAÇÃO COMPATÍVEL COM ENTRADA PARCIAL — CONFIRMADA NO FECHAMENTO",
    "aguardar": "NÍVEL RECUPERADO, MAS CONFIRMAÇÃO DE FORÇA INSUFICIENTE — AGUARDAR",
    "realizacao_agressiva": "JANELA AGRESSIVA DE REALIZAÇÃO PARCIAL — RESISTÊNCIA RELEVANTE EM TESTE",
    "alta_perdendo_forca": "ALTA PERDENDO FORÇA — POSSÍVEL JANELA DE REALIZAÇÃO PARCIAL",
    "rompimento_falhou": "ROMPIMENTO FALHOU / RESISTÊNCIA REJEITADA — FORÇA DE ALTA INSUFICIENTE",
    "realizacao_confirmada": "CONFIGURAÇÃO COMPATÍVEL COM REALIZAÇÃO PARCIAL — CONFIRMADA NO FECHAMENTO",
    "ema_diaria": "PERDA DA EMA89 DIÁRIA — DETERIORAÇÃO",
    "recuperacao": "RECUPERAÇÃO INTRADIÁRIA PROVISÓRIA",
}

def threshold(n, *values):
    if any(x is not True and x is not False and x is not None for x in values):
        raise ValueError("evidência fora do contrato")
    positives = sum(v is True for v in values)
    if positives >= n:
        return True
    if positives + values.count(None) < n:
        return False
    return None

def every(*values):
    return threshold(len(values), *values)

def some(*values):
    return threshold(1, *values)

def rules(pair, evidence: Mapping):
    """Uma ocorrência e um lado por chamada, com grupos independentes.
    O chamador deve reter a fonte, a data e o nível de cada evidência.
    Resultado é elegibilidade da categoria antes da fusão e da novidade.
    """
    f = evidence.get
    buy = f("reacao_suporte")
    sell = f("rejeicao_resistencia")
    near = f("relevancia_tatica")
    weak = f("falha_rompimento")
    support = f("perda_suporte_importante")
    damage = f("deterioracao_estrutural")
    above = f("fechou_claramente_acima_regiao")
    volume_buy = False if pair in ("USD/BRL","XMR/USD") else f("volume_compra")
    volume_sell = False if pair=="USD/BRL" else f("volume_venda")
    full_strength = every(f("rsi_nao_deteriora"), f("di_mais_dominante_claro"),
                          f("dmi_compativel_compra"), f("adx_compativel"),
                          f("estrutura_alta_preservada"), f("semanal_compra"))
    buy_price = some(buy,f("estrutura_reacao_compradora"))
    sell_price = some(sell,f("estrutura_reacao_vendedora"))
    buy_rsi, sell_rsi = f("rsi_compra"), f("rsi_venda")
    buy_dmi, sell_dmi = f("dmi_compra"), f("dmi_venda")
    out = {
        ("troca_agressiva" if pair=="XMR/BTC" else "entrada_agressiva"):
            every(near,buy,some(buy_rsi,buy_dmi)),
        "pullback": every(near,buy_price,f("semanal_compra"),threshold(
            3,buy_price,buy_rsi,buy_dmi,volume_buy,f("recuperou_resistencia_distinta"))),
        "entrada_confirmada": every(near,above,full_strength),
        "aguardar": every(near,above,f("forca_insuficiente"),
                          full_strength is not True),
        "ema_diaria": every(f("fechou_abaixo_ema"),some(near,f("semanal_cedendo")),
            threshold(2,f("rsi_continua_caindo"),f("di_menos_acelera"),f("di_mais_enfraquece_claro"),
                      f("candle_vendedor_relevante"),support,f("perda_zona_importante"),
                      f("recuperacao_ema_falhou"),f("volume_venda") if pair=="USDT/BRL" else False)),
        "recuperacao": every(near,f("deterioracao_entregue"),f("vela_em_formacao"),
            f("mudanca_operacional"),threshold(2,f("recuperou_suporte_ou_ema"),f("divergencia_sumiu"),
                buy_rsi,f("di_menos_parou"),f("di_mais_reagiu"),f("recuperou_queda"),
                f("semanal_compra"),f("volume_compra") if pair=="USDT/BRL" else False))
    }
    if pair!="XMR/BTC":
        out.update({
            "realizacao_agressiva":every(near,sell,some(sell_rsi,sell_dmi)),
            "alta_perdendo_forca":every(near,sell_price,f("semanal_venda"),threshold(
                3,sell_price,sell_rsi,sell_dmi,volume_sell,f("perdeu_suporte_distinto"))),
            "rompimento_falhou":every(near,weak,threshold(2,f("rsi_deteriorando"),f("di_mais_cai"),
                f("di_menos_reage"),f("candle_vendedor_relevante"),f("perdeu_suporte_distinto"),
                f("divergencia_bearish"),volume_sell if pair=="USDT/BRL" else False)),
            "realizacao_confirmada":every(f("relevancia_horizonte"),f("justifica_reduzir"),
                some(every(some(weak,sell),some(damage,support)),every(support,damage)))
        })
    if pair=="XMR/USD":
        out["realizacao_confirmada"]=every(f("relevancia_horizonte"),some(weak,sell,support),damage,
            f("dmi_enfraquece_claro"),f("rsi_enfraquece_claro"),f("semanal_venda"))
        breakout=f("fechou_acima_resistencia_macro_efetiva")
        out["rompimento_macro"]=every(f("relevancia_horizonte"),breakout,f("rsi_nao_deteriora"),
            f("di_mais_saudavel"),f("di_menos_compativel"),f("estrutura_preservada"),f("semanal_compra"))
        out["rompimento_macro_sem_forca"]=every(f("relevancia_horizonte"),breakout,f("forca_insuficiente"))
        out["reteste_macro"]=every(f("relevancia_horizonte"),f("rompimento_macro_anterior"),
                                    f("defesa_macro_real"),f("confluencia_tecnica"))
    return out

# Para a seção especial sem título padronizado, usar literalmente o cabeçalho do prompt.
for _especial in ('rompimento_macro','rompimento_macro_sem_forca','reteste_macro'):
    TITLES[_especial]='Rompimento da resistência XMR/USD'
