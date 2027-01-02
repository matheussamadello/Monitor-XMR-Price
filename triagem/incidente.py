"""Observações de falhas fornecidas pelo replay. Nenhuma ação remota."""
class Incidente:
    def __init__(self):
        self.last=None
        self.stale=self.unreadable=0
        self.notified_stale=self.notified_unreadable=False

    def observe(self,occurrence,age,active,any_source):
        if self.last is not None and occurrence<=self.last:
            return None
        self.last=occurrence
        if any_source:
            self.unreadable=0
            self.notified_unreadable=False
        else:
            self.unreadable+=1
        if age is not None and age<=90:
            self.stale=0
            self.notified_stale=False
        elif age is not None and not active:
            self.stale+=1
        if self.stale>=3 and not self.notified_stale:
            self.notified_stale=True
            if not self.notified_unreadable:return "relatório desatualizado após tentativas consecutivas"
        if self.unreadable>=4 and not self.notified_unreadable:
            self.notified_unreadable=True
            if not self.notified_stale:return "relatório indisponível"
        return None
