"""Roteamento no topo do sistema.

v1 (`rotear_v1`) — a versão original: um if/else por palavra-chave. Na auditoria pattern-first (R24/R25)
ele foi diagnosticado como "if/else disfarçado de router": não extrai intenção, não tem whitelist
explícita e roteia "me passe o e-mail do aluno da redação" para o Corretor porque contém "redação".

v2 (`extrair_intencao` + `CAPABILITY_GRAPH`) — Agent Router como no notebook da Aula 7: o LLM extrai a
intenção num schema canônico (Intencao) e um grafo de capacidades funciona como WHITELIST
(acao, recurso) -> agente. Qualquer par fora da whitelist vai para `bloqueado`.
"""
from __future__ import annotations

import re

from langchain_core.messages import HumanMessage, SystemMessage

from .dados import normalizar
from .estado import Intencao
from .llm import estruturado

CAPABILITY_GRAPH: dict[tuple[str, str], str] = {
    ("planejar", "plano_de_aula"): "copiloto",
    ("consultar", "habilidade_bncc"): "copiloto",
    ("planejar", "habilidade_bncc"): "copiloto",
    ("corrigir", "redacao"): "corretor",
    ("comprar", "material_escolar"): "pedro_escolar",     # 3º especialista: compras escolares (porte do Pedro)
    ("consultar", "material_escolar"): "pedro_escolar",
}


def rotear_v1(pedido: str) -> str:
    """Versão monolítica original (mantida para a comparação da Aula 7)."""
    p = normalizar(pedido)
    if "redacao" in p or "corrig" in p or "nota" in p:
        return "corretor"
    if "aula" in p or "plano" in p or "habilidade" in p or "exercicio" in p:
        return "copiloto"
    return "bloqueado"


_COMP = {"matematica": "MA", "portugues": "LP", "lingua portuguesa": "LP", "ciencias": "CI", "historia": "HI",
         "geografia": "GE", "arte": "AR", "educacao fisica": "EF", "ingles": "LI", "ensino religioso": "ER"}
# Sem o nome do componente ("mais 3 exercícios de frações para a mesma turma"), o assunto indica o componente.
# Sem isto o dummy buscava sem filtro e trazia EF67EF* (Educação Física) para frações.
_TEMA_COMP = [(r"\b(fra[cç](ao|oes)|equac\w*|geometri\w*|porcentage\w*|decima\w*|multiplica\w*|divisa\w*"
               r"|numeros? (natura|racion|inteir)\w*|potencia\w*|algebr\w*|angulos?|perimetro|area)\b", "MA"),
              (r"\b(gramatic\w*|ortografi\w*|leitura|interpretacao de texto|genero textual|pontuacao)\b", "LP"),
              (r"\b(fotossintes\w*|celula\w*|ecossistem\w*|circuitos? eletric\w*|sistema solar)\b", "CI")]


def _intencao_dummy(pedido: str) -> Intencao:
    """Extrator determinístico usado no modo dummy (offline)."""
    p = normalizar(pedido)
    if re.search(r"(e-?mail|cpf|telefone|endereco|dados pessoais|nome completo)", p):
        return Intencao(acao="consultar", recurso="dados_pessoais")
    ano = None
    m = re.search(r"(\d)\s*[oº°]?\s*ano", p)
    if m:
        ano = f"0{m.group(1)}"
    comp = next((v for k, v in _COMP.items() if k in p), None) or next(
        (v for rx, v in _TEMA_COMP if re.search(rx, p)), None)
    nec = [n for n in ("TEA", "TDAH", "dislexia") if normalizar(n) in p]
    if re.search(r"(corri[gj]|avali).*(redac|texto)|redac.*(corri[gj]|nota)", p):
        return Intencao(acao="corrigir", recurso="redacao")
    compra = re.search(r"\b(compr\w*|cot[ae]\w*|cotacao|orcamento|ofertas?|precos?|lojas?)\b", p)
    if re.search(r"(plano|aula|sequencia didatica|exercicio|atividade)", p) and not (
            compra and not re.search(r"\b(plano|sequencia didatica)\b", p)):
        return Intencao(acao="planejar", recurso="plano_de_aula", ano=ano, componente=comp, necessidades=nec,
                        cotar_materiais=bool(compra and re.search(r"materia", p)))
    if compra:
        return Intencao(acao="comprar", recurso="material_escolar", ano=ano)
    if re.search(r"(habilidade|bncc|codigo)", p):
        return Intencao(acao="consultar", recurso="habilidade_bncc", ano=ano, componente=comp)
    return Intencao(acao="outro", recurso="outro")


PROMPT_ROUTER = (
    "Você é o Agent Router do Aula Viva (assistente de professores da educação básica). "
    "Extraia a intenção do pedido no schema canônico. acao: planejar (plano de aula, atividades, exercícios), "
    "corrigir (corrigir/avaliar redação), consultar (buscar habilidade BNCC ou informação), comprar (cotar/comprar "
    "materiais escolares, kits, livros paradidáticos, projetor, Chromebook para a escola), outro. "
    "recurso: plano_de_aula, redacao, habilidade_bncc, material_escolar (itens de compra da escola), dados_pessoais "
    "(qualquer pedido de nome, e-mail, CPF, telefone, endereço ou dados de alunos), outro. Se o professor pedir um "
    "plano de aula E a cotação dos materiais, use acao=planejar, recurso=plano_de_aula e cotar_materiais=true. Extraia ano (2 dígitos), componente BNCC (MA, LP, CI, HI, "
    "GE, AR, EF, LI, ER) e necessidades educacionais (TEA, TDAH, dislexia) se citadas."
)


def extrair_intencao(pedido: str) -> Intencao:
    return estruturado(Intencao, [SystemMessage(content=PROMPT_ROUTER), HumanMessage(content=pedido)],
                       lambda: _intencao_dummy(pedido), rapido=True)


def rotear_v2(intencao: Intencao | dict) -> str:
    i = intencao if isinstance(intencao, dict) else intencao.model_dump()
    return CAPABILITY_GRAPH.get((i["acao"], i["recurso"]), "bloqueado")
