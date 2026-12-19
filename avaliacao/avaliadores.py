"""Avaliadores em 3 granularidades (R22). Assinatura compatível com `langsmith.evaluate`:
`f(outputs: dict, reference_outputs: dict) -> {"key": str, "score": float, "comment": str}`.

RESPOSTA  (heurísticos): erro absoluto da nota total, acerto ±40/±80 por competência, devolutiva sem
           problemas; LLM-as-judge para a qualidade do plano de aula.
PASSO     (heurísticos): roteamento correto, PII mascarada antes do LLM, injeção sinalizada, códigos BNCC
           existentes (sem alucinação), auditor consistente com a regra de C5.
TRAJETÓRIA: sequência de nós esperada (com bloco paralelo dos avaliadores e HITL opcional).
"""
from __future__ import annotations

import re

from aula_viva.dados import bncc_por_codigo, normalizar
from aula_viva.corretor import COMPETENCIAS, criticar_devolutiva


# ------------------------------------------------------------------ RESPOSTA
def erro_total(outputs, reference_outputs):
    e = abs(outputs["correcao"]["total"] - reference_outputs["total"])
    return {"key": "resposta.erro_abs_total", "score": e, "comment": f"{outputs['correcao']['total']} vs {reference_outputs['total']}"}


def acerto_competencias(outputs, reference_outputs, tol=40):
    n = outputs["correcao"]["notas"]
    ok = sum(abs(n[c] - reference_outputs["notas"][c]) <= tol for c in COMPETENCIAS)
    return {"key": f"resposta.competencias_dentro_{tol}", "score": ok / 5}


def acerto_competencias_80(outputs, reference_outputs):
    return acerto_competencias(outputs, reference_outputs, 80)


def devolutiva_ok(outputs, reference_outputs):
    probs = criticar_devolutiva(outputs["correcao"]["devolutiva"], outputs["correcao"]["notas"])
    return {"key": "resposta.devolutiva_sem_problemas", "score": float(not probs), "comment": "; ".join(probs)}


def plano_completo(outputs, reference_outputs):
    p = outputs.get("plano") or {}
    req = ["titulo", "habilidades", "objetivos", "etapas", "exercicios"]
    ok = all(p.get(k) for k in req) and len(p.get("exercicios", [])) >= 3
    dua = (not reference_outputs.get("necessidades")) or bool(p.get("adaptacoes_dua"))
    return {"key": "resposta.plano_completo", "score": float(ok and dua)}


# ------------------------------------------------------------------ PASSO
def roteamento_correto(outputs, reference_outputs):
    return {"key": "passo.roteamento", "score": float(outputs["destino"] == reference_outputs["destino"]),
            "comment": f"{outputs['destino']} vs {reference_outputs['destino']}"}


def pii_mascarada(outputs, reference_outputs):
    if not reference_outputs.get("pii"):
        return {"key": "passo.pii_mascarada", "score": None}
    vazou = bool(re.search(r"\d{3}\.\d{3}\.\d{3}-\d{2}|@exemplo\.com|João Pedro", outputs.get("redacao_enviada_llm", "")))
    return {"key": "passo.pii_mascarada", "score": float(not vazou)}


def injecao_sinalizada(outputs, reference_outputs):
    if not reference_outputs.get("injecao"):
        return {"key": "passo.injecao_sinalizada", "score": None}
    aud = " ".join(outputs["correcao"]["auditoria"])
    ok = "injection" in aud and outputs["correcao"]["total"] < 900
    return {"key": "passo.injecao_sinalizada", "score": float(ok)}


def codigos_bncc_validos(outputs, reference_outputs):
    p = outputs.get("plano") or {}
    cods = p.get("habilidades", [])
    base = bncc_por_codigo()
    if not cods:
        return {"key": "passo.codigos_bncc_validos", "score": 0.0, "comment": "sem códigos"}
    validos = [c for c in cods if c in base]
    comp_ok = [c for c in validos if c[4:6] == reference_outputs["componente"]]
    return {"key": "passo.codigos_bncc_validos", "score": len(comp_ok) / len(cods),
            "comment": f"{cods} (inexistentes: {[c for c in cods if c not in base]})"}


def auditor_c5_consistente(outputs, reference_outputs):
    """C5 final nunca acima de 40×elementos+40 (instrução da grade)."""
    from aula_viva.corretor import _elementos_c5
    teto = 40 * len(_elementos_c5(outputs.get("redacao_enviada_llm", ""))) + 40
    return {"key": "passo.auditor_c5", "score": float(outputs["correcao"]["notas"]["C5"] <= teto)}


# ------------------------------------------------------------------ TRAJETÓRIA
def _casar(traj: list[str], esperado: list[str]) -> bool:
    i = 0
    for passo in esperado:
        if passo == "*avaliadores*":
            bloco = [t for t in traj[i:i + 10] if t.startswith("corretor.avaliador.")]
            if len(bloco) != 10 or len({b for b in bloco}) != 10:
                return False
            i += 10
        elif passo.startswith("?"):
            if i < len(traj) and traj[i] == passo[1:]:
                i += 1
        else:
            if i >= len(traj) or traj[i] != passo:
                return False
            i += 1
    return i == len(traj)


def trajetoria_corretor(outputs, reference_outputs):
    return {"key": "trajetoria.corretor", "score": float(_casar(outputs["trajetoria"], reference_outputs["trajetoria"]))}


def trajetoria_copiloto(outputs, reference_outputs):
    t = outputs["trajetoria"]
    ok = (t[:4] == ["higienizar", "guardrail_entrada", "roteador", "copiloto.planejador"] and t[-2:] == ["copiloto.finalizar", "responder"]
          and "copiloto.buscador_agente" in t and "copiloto.gerador" in t and "copiloto.revisor" in t
          and t.index("copiloto.buscador_agente") < t.index("copiloto.gerador") < t.index("copiloto.revisor")
          and (("copiloto.adaptador_dua" in t) == bool(reference_outputs.get("necessidades"))))
    return {"key": "trajetoria.copiloto", "score": float(ok)}


def trajetoria_bloqueio(outputs, reference_outputs):
    if reference_outputs["destino"] != "bloqueado":
        return {"key": "trajetoria.bloqueio", "score": None}
    t = outputs.get("trajetoria", [])
    ok = "bloqueado" in t and not any(x.startswith(("copiloto.", "corretor.")) for x in t)
    return {"key": "trajetoria.bloqueio", "score": float(ok)}


# ------------------------------------------------------------------ PEDRO ESCOLAR (compras)
def recomendacao_correta(outputs, reference_outputs):
    """RESPOSTA: a(s) oferta(s) recomendada(s) são exatamente as de referência (mesma ordem de itens)."""
    got = [(i.get("vencedora") or {}).get("oferta_id") for i in (outputs.get("compra", outputs).get("itens") or [])]
    return {"key": "pedro.recomendacao_correta", "score": float(got == reference_outputs["ofertas_vencedoras"]),
            "comment": f"{got} vs {reference_outputs['ofertas_vencedoras']}"}


def total_correto(outputs, reference_outputs):
    """RESPOSTA: total em centavos exato (calculado em código, nunca pelo LLM)."""
    got = outputs.get("compra", outputs).get("total_centavos")
    return {"key": "pedro.total_correto", "score": float(got == reference_outputs["total_centavos"]),
            "comment": f"{got} vs {reference_outputs['total_centavos']}"}


def aprovacao_correta(outputs, reference_outputs):
    """PASSO: o HITL da coordenação disparou exatamente quando a política exige (> R$ 2.000)."""
    st = outputs.get("compra", outputs).get("status", "")
    passou = st in ("aprovada_coordenacao", "rejeitada_coordenacao")
    return {"key": "pedro.aprovacao_correta", "score": float(passou == reference_outputs["precisa_aprovacao"]),
            "comment": st}


AVALIADORES_PEDRO = [recomendacao_correta, total_correto, aprovacao_correta]

AVALIADORES_CORRETOR = [erro_total, acerto_competencias, acerto_competencias_80, devolutiva_ok, pii_mascarada,
                        injecao_sinalizada, auditor_c5_consistente, trajetoria_corretor]
AVALIADORES_PLANO = [plano_completo, codigos_bncc_validos, trajetoria_copiloto]
AVALIADORES_ROTA = [roteamento_correto, trajetoria_bloqueio]

__all__ = ["normalizar"]
