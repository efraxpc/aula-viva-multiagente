"""Estados do Aula Viva.

Protocolo de cooperação (R10):
- MEMÓRIA COMPARTILHADA = chaves de `AulaVivaState` (grafo pai, persistidas no checkpointer por thread):
  messages, pedido, intencao, destino, redacao, tema, plano, correcao, resposta, trajetoria, guardrail.
- MEMÓRIA PRIVADA = chaves que só existem no schema de cada subgrafo (CopilotoState / CorretorState /
  PedroEscolarState):
  rascunhos, mensagens do ReAct, críticas do revisor, notas parciais de cada avaliador, rodadas de
  consenso, mensagens do ReAct de compras, alternativas descartadas, trechos de política. Como o subgrafo é adicionado como nó e o pai não declara essas chaves, o LangGraph não as
  propaga de volta: só o resultado consolidado (`plano` / `correcao` / `compra`) volta ao pai.
- `preferencias_compra` (ex.: lojas nacionais) é memória COMPARTILHADA de longo prazo da thread: só é gravada
  quando o professor pede explicitamente (regra herdada do Pedro, src/pedro/memory.py + agent.py).
"""
from __future__ import annotations

import operator
from typing import Annotated, Any, Literal, Optional, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field


# ---------------------------------------------------------------- schemas estruturados (R14)
def acumular(a: list | None, b: list | None) -> list:
    """Reducer da trilha de nós. '__reset__' zera no início de cada turno; se um subgrafo devolve a lista
    completa (prefixo igual), não duplica."""
    a, b = a or [], b or []
    if b and b[0] == "__reset__":
        return b[1:]
    if a and len(b) >= len(a) and b[: len(a)] == a:
        return b
    return a + b


class Intencao(BaseModel):
    """Intenção canônica extraída pelo Agent Router (Aula 7: action/resource + whitelist)."""
    acao: Literal["planejar", "corrigir", "consultar", "comprar", "outro"] = Field(description="Verbo canônico do pedido.")
    recurso: Literal["plano_de_aula", "redacao", "habilidade_bncc", "material_escolar", "dados_pessoais", "outro"] = Field(
        description="Objeto do pedido.")
    ano: Optional[str] = Field(default=None, description="Ano escolar com 2 dígitos (ex.: '06'), se citado.")
    componente: Optional[Literal["MA", "LP", "CI", "HI", "GE", "AR", "EF", "LI", "ER"]] = Field(
        default=None, description="Componente curricular BNCC, se citado.")
    necessidades: list[str] = Field(default_factory=list, description="Ex.: ['TEA','TDAH','dislexia'].")
    cotar_materiais: bool = Field(default=False, description="True se o professor pede um plano de aula E a cotação "
                                                             "dos materiais necessários (fluxo Copiloto → Pedro Escolar).")


class NotaCompetencia(BaseModel):
    competencia: Literal["C1", "C2", "C3", "C4", "C5"]
    nota: int = Field(description="Nota 0-200 em múltiplos de 40 (0,40,80,120,160,200).")
    justificativa: str = Field(description="Justificativa citando o descritor do nível da grade INEP.")
    evidencias: list[str] = Field(default_factory=list, description="Trechos da redação que sustentam a nota.")
    elementos_c5: list[str] = Field(default_factory=list,
                                    description="Só C5: elementos presentes (agente, ação, modo/meio, efeito/finalidade, detalhamento).")


class Exercicio(BaseModel):
    """Exercício estruturado (R14 — saída estruturada): pronto para virar folha do aluno/professor."""
    numero: int = Field(default=0, description="Número sequencial do exercício (1, 2, 3...).")
    enunciado: str
    tipo: Literal["múltipla escolha", "aberta", "prática"] = Field(
        default="aberta", description="múltipla escolha (com 4 alternativas), aberta ou prática (atividade mão na massa).")
    alternativas: list[str] = Field(default_factory=list,
                                    description="Só múltipla escolha: exatamente 4 alternativas, sem a letra.")
    gabarito: str = Field(default="", description="Resposta esperada; em múltipla escolha comece pela letra (ex.: 'B) 2/4').")
    habilidade: str = Field(description="Código BNCC trabalhado (ex.: EF06MA07).")
    nivel: Literal["fácil", "médio", "desafio"] = "médio"
    bloom: str = Field(default="", description="Nível da taxonomia de Bloom (lembrar, compreender, aplicar, analisar, avaliar, criar).")
    tempo_min: int = Field(default=10, description="Tempo estimado em minutos.")
    versao_dua: str = Field(default="", description="Versão adaptada (DUA): linguagem simples, frases curtas, um passo por linha.")
    apoio_visual: str = Field(default="", description="Sugestão de apoio visual/concreto para a versão adaptada.")


class PlanoDeAula(BaseModel):
    titulo: str
    ano: str
    componente: str
    habilidades: list[str] = Field(description="Códigos BNCC EXISTENTES (validados contra a base).")
    objetivos: list[str]
    etapas: list[str] = Field(description="Sequência didática (abertura, desenvolvimento, fechamento).")
    exercicios: list[Exercicio]
    adaptacoes_dua: list[str] = Field(default_factory=list, description="Adaptações DUA (TEA/TDAH/dislexia).")
    duracao_min: int = 50


class RelatorioCorrecao(BaseModel):
    notas: dict[str, int]
    total: int
    justificativas: dict[str, str]
    devolutiva: str
    auditoria: list[str]
    revisado_por_professor: bool = False
    degradado: list[str] = Field(default_factory=list, description="Competências avaliadas por fallback (watchdog).")


# ---------------------------------------------------------------- estado do grafo pai (compartilhado)
class AulaVivaState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    pedido: str
    perfil: Literal["professor", "aluno", "desconhecido"]
    guardrail: dict
    intencao: dict
    destino: str
    redacao: str
    tema: str
    plano: dict
    correcao: dict
    resposta: str
    pausado: bool                               # kill switch do professor (por thread)
    exigir_revisao: bool                        # política da escola: toda nota passa pelo professor
    pedido_compra: dict                         # handoff Copiloto → Pedro Escolar (materiais do plano)
    compra: dict                                # resultado consolidado do Pedro Escolar
    preferencias_compra: dict                   # memória compartilhada de longo prazo (explícita)
    trajetoria: Annotated[list[str], acumular]


# ---------------------------------------------------------------- subgrafo Copiloto (privado + chaves comuns)
class CopilotoState(TypedDict, total=False):
    pedido: str
    intencao: dict
    plano: dict                                  # compartilhada (sai para o pai)
    trajetoria: Annotated[list[str], acumular]
    # privadas
    msgs_react: Annotated[list[AnyMessage], add_messages]
    passos: list[str]
    passo_atual: int
    habilidades: list[dict]
    rascunho: dict
    criticas: Annotated[list[str], operator.add]
    ciclos_reflexao: int


# ---------------------------------------------------------------- subgrafo Corretor (privado + chaves comuns)
class CorretorState(TypedDict, total=False):
    redacao: str
    tema: str
    guardrail: dict
    exigir_revisao: bool
    correcao: dict                               # compartilhada (sai para o pai)
    trajetoria: Annotated[list[str], acumular]
    # privadas
    avaliacoes: Annotated[list[dict], operator.add]   # uma por (competência, passada)
    consenso: dict
    rodadas_consenso: list[dict]
    auditoria: dict
    discrepancia: dict
    decisao_professor: dict
    devolutiva: str
    criticas_devolutiva: list[str]


# ---------------------------------------------------------------- subgrafo Pedro Escolar (privado + chaves comuns)
class PedroEscolarState(TypedDict, total=False):
    pedido: str
    intencao: dict
    pedido_compra: dict                          # compartilhada (handoff do Copiloto)
    preferencias_compra: dict                    # compartilhada (memória explícita da thread)
    compra: dict                                 # compartilhada (sai para o pai)
    trajetoria: Annotated[list[str], acumular]
    # privadas
    solicitacao: dict                            # pedido interpretado (itens, orçamento, prazo, CEP)
    faltantes: list[str]
    msgs_react: Annotated[list[AnyMessage], add_messages]
    itens_resolvidos: list[dict]
    cep_info: dict
    comparacoes: list[dict]
    politicas: list[dict]
    alertas_bncc: list[str]                      # itens sem vínculo com habilidade BNCC do plano (ESC-BNCC-01)
    verificacao: list[str]
    explicacao: str
    decisao_coordenacao: dict


class AvaliadorInput(TypedDict):
    """Payload do Send() para cada avaliador (fan-out). O avaliador NÃO vê as notas dos outros."""
    competencia: str
    passada: str
    redacao: str
    tema: str


Json = dict[str, Any]
