# Política FICTÍCIA de dados pessoais (LGPD) em compras e equipamentos · DEMONSTRAÇÃO

**Identificador:** ESC-LGPD-01 · **Versão:** 1.0 · **Origem:** corpus sintético do Aula Viva; inspirado nos princípios da LGPD (Lei 13.709/2018, art. 14 sobre dados de crianças e adolescentes). Não é orientação jurídica.

## Dados de alunos nunca vão para as lojas
O pedido de compra enviado a qualquer loja contém apenas o item, a quantidade, o CEP e o endereço da escola. Nomes, e-mails, CPF ou listas de alunos não são compartilhados com lojas nem marketplaces. O assistente mascara dados pessoais antes de qualquer modelo de linguagem.

## Chromebooks e equipamentos com contas
Chromebooks e outros equipamentos com login devem ser cadastrados em contas gerenciadas pela escola, nunca em contas pessoais de alunos. A configuração das contas é feita pela equipe da escola depois da entrega; a loja não recebe dados de alunos para isso.

## Entrega
A entrega é sempre no endereço da escola (CEP informado pelo professor), conferido pela API pública ViaCEP. Lojas que não entregam na UF da escola são descartadas pelo motivo "entrega".
