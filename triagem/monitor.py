"""Avaliador local da regra macro EMA89 semanal. Sem transporte de rede."""
import argparse
import hashlib
import json
import math
import sqlite3
from datetime import datetime
from pathlib import Path

PAIRS = {"USD": ("USD/BRL", "USDT/BRL"), "BTC": ("BTC/USD",),
         "XMR": ("XMR/USD", "XMR/BTC")}
TITLES = {"acima": "CONTEXTO MACRO ALTERADO — EMA89 SEMANAL RECUPERADA NO FECHAMENTO",
          "abaixo": "CONTEXTO MACRO ALTERADO — EMA89 SEMANAL PERDIDA NO FECHAMENTO"}
SCOPE = "somente EMA89 semanal"
QUIET = "análise concluída sem evento"
PENDING = "evento pendente de entrega"
INCOMPLETE = "execução incompleta"


def connect(path):
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE IF NOT EXISTS cursor(monitor TEXT PRIMARY KEY, stamp TEXT, digest TEXT);
        CREATE TABLE IF NOT EXISTS batch(ticket TEXT PRIMARY KEY, monitor TEXT, payload TEXT,
                                         receipt TEXT);
        CREATE TABLE IF NOT EXISTS seen(monitor TEXT, pair TEXT, event_id TEXT, ticket TEXT,
                                        PRIMARY KEY(monitor,pair,event_id));
    """)
    return db


def snapshot(db, monitor):
    rows = db.execute("SELECT ticket,payload FROM batch WHERE monitor=? AND receipt IS NULL "
                      "ORDER BY rowid LIMIT 1", (monitor,)).fetchone()
    return None if rows is None else {"ticket": rows[0], **json.loads(rows[1])}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def extract(monitor, report, pairs=None):
    stamp = report["timestamp"]
    require(datetime.strptime(stamp, "%Y-%m-%d %H:%M UTC").strftime("%Y-%m-%d %H:%M UTC")
            == stamp == report["cabecalho"]["timestamp"], "timestamp inconsistente")
    events = []
    for pair in (pairs or PAIRS[monitor]):
        weekly = report["semanal"][pair]
        require(isinstance(report["diario"][pair], dict) and isinstance(weekly, dict),
                "bloco inválido: " + pair)
        require(not weekly.get("falha"), "falha semanal: " + pair)
        state = weekly["ema89_semanal_estado"]
        require(state in ("neutra", "pendente", "confirmada", "cancelada"),
                "estado semanal indisponível: " + pair)
        direction = weekly["ema89_semanal_confirmacao"]
        eid = weekly["ema89_semanal_evento_id"]
        if direction == "nenhum":
            require(eid is None, "ID contraditório: " + pair)
            continue
        require(direction in TITLES and state == "confirmada" and
                direction == weekly["ema89_semanal_direcao"] and
                isinstance(eid, str) and eid.strip(), "confirmação inválida: " + pair)
        date = weekly["ultimo_fechamento_data"]
        require(date == weekly["ema89_semanal_confirmada_em"] and
                datetime.strptime(date, "%Y-%m-%d").strftime("%Y-%m-%d") == date,
                "semana de confirmação inconsistente")
        close, distance = weekly["ultimo_fechamento_close"], weekly["distancia_ema89_fechada_atr"]
        require(all(type(v) in (float, int) and math.isfinite(v) for v in (close, distance))
                and close > 0, "métrica semanal inválida")
        events.append(dict(par=pair, id=eid, titulo=TITLES[direction], semana=date,
                           fechamento=close, distancia_atr=distance))
    return stamp, events


def analyze(db, monitor, path):
    try:
        raw = Path(path).read_bytes()
        stamp, events = extract(monitor, json.loads(raw.decode("utf-8")))
        digest = hashlib.sha256(raw).hexdigest()
        with db:
            db.execute("BEGIN IMMEDIATE")
            last = db.execute("SELECT stamp,digest FROM cursor WHERE monitor=?", (monitor,)).fetchone()
            require(not last or stamp != last[0] or digest == last[1],
                    "conteúdo conflitante para o mesmo timestamp")
            new = []
            if last and stamp <= last[0]:
                result = "relatório já processado ou anterior"
            else:
                for event in events:
                    known = db.execute("SELECT 1 FROM seen WHERE monitor=? AND pair=? AND event_id=?",
                                       (monitor, event["par"], event["id"])).fetchone()
                    if not known:
                        new.append(event)
                if new:
                    payload = json.dumps(dict(monitor=monitor, timestamp=stamp, eventos=new),
                                         ensure_ascii=False, sort_keys=True)
                    ticket = hashlib.sha256(payload.encode()).hexdigest()
                    db.execute("INSERT INTO batch VALUES (?,?,?,NULL)", (ticket, monitor, payload))
                    db.executemany("INSERT INTO seen VALUES (?,?,?,?)",
                                   [(monitor, e["par"], e["id"], ticket) for e in new])
                db.execute("INSERT OR REPLACE INTO cursor VALUES (?,?,?)", (monitor, stamp, digest))
                result = "novo" if new else ("duplicado" if events else "sem confirmação")
            pending = snapshot(db, monitor)
            return dict(escopo=SCOPE, estado=PENDING if pending else QUIET,
                        leitura=result, entrega=pending)
    except (OSError, ValueError, TypeError, KeyError) as err:
        return dict(escopo=SCOPE, estado=INCOMPLETE, erro=str(err), entrega=snapshot(db, monitor))


def confirm_delivery(db, monitor, ticket, receipt):
    """Somente após recibo do consumidor. No laboratório, o recibo é simulado."""
    require(isinstance(receipt, str) and receipt.strip(), "recibo ausente")
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT receipt FROM batch WHERE ticket=? AND monitor=?",
                         (ticket, monitor)).fetchone()
        require(row is not None, "ticket desconhecido")
        require(row[0] in (None, receipt), "recibo conflitante")
        db.execute("UPDATE batch SET receipt=? WHERE ticket=? AND monitor=?", (receipt,ticket,monitor))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("db")
    p.add_argument("monitor", choices=PAIRS)
    actions = p.add_subparsers(dest="action", required=True)
    actions.add_parser("analisar").add_argument("arquivo")
    actions.add_parser("pendente")
    ack = actions.add_parser("confirmar-local")
    ack.add_argument("ticket")
    ack.add_argument("recibo")
    a = p.parse_args()
    db = connect(a.db)
    if a.action == "analisar":
        out = analyze(db, a.monitor, a.arquivo)
    elif a.action == "pendente":
        out = snapshot(db, a.monitor)
    else:
        confirm_delivery(db, a.monitor, a.ticket, a.recibo)
        out = {"recibo_local": a.recibo}
    print(json.dumps(out, ensure_ascii=False))
