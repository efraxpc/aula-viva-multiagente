import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from aula_viva.grafo import *
from aula_viva.dados import redacoes, temas
from langgraph.types import Command
g=construir_grafo(MemorySaver())
r=g.invoke(entrada('Crie um plano de aula de matemática para o 6º ano sobre frações para turma com aluno com TDAH'),{'configurable':{'thread_id':'p'}})
print(r['resposta'][-400:]); print(r['trajetoria'])
for red in redacoes():
  cfg={'configurable':{'thread_id':'c-'+red['id']}}
  r=g.invoke(entrada('Corrija esta redação',red['texto'],temas()[red['tema']]),cfg)
  if '__interrupt__' in r:
    print(red['id'],'INTERRUPT', r['__interrupt__'][0].value['achados_auditor'][-1][:120])
    r=g.invoke(Command(resume={'acao':'aprovar'}),cfg)
  c=r['correcao']; print(red['id'],c['notas'],c['total'],'ref',sum(red['referencia'].values()), red['referencia'], c['auditoria'][:2])
print(r['trajetoria'])
print(r['resposta'][:900])
