"""Lista de revisão. Nunca usa pontuação inventada para autorizar decisão."""
from regras import rules

def checklist(pair,o):
    names=list(rules(pair,{}))
    blocked=[]
    if not o["abaixo_ema_diaria"]:blocked.append("ema_diaria")
    if pair=="XMR/USD" and not o["acima_teto_manual"]:
        blocked.extend(["rompimento_macro","rompimento_macro_sem_forca"])
    return {"avaliar":[n for n in names if n not in blocked]+["manutencao","estrutura_semanal","atrasados","invalidacao"],
            "bloqueadas_no_ultimo_fechamento":blocked}
