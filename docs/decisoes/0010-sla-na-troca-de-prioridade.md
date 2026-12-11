# 0010. SLA quando a prioridade muda

## Contexto
Um chamado P4 pode virar P1 dois dias depois de aberto. É preciso escolher de onde o novo prazo conta.

## Decisão
O prazo da nova prioridade conta desde a abertura, descontadas as pausas. Se a primeira resposta já foi dada, o prazo dela não muda.

## Alternativas
- **Reiniciar o relógio na troca:** mudar a prioridade apagaria atrasos, e o indicador deixaria de valer.
- **Manter o prazo antigo:** um chamado crítico ficaria com dias de prazo.

## Consequências
Um chamado antigo promovido a P1 pode já nascer violado. É o efeito desejado: mostra que a urgência demorou a ser percebida. Baixar a prioridade dá mais prazo, e por isso toda mudança fica no histórico.
