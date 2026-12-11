# 0011. Importação do inventário: tudo ou nada

## Contexto
O inventário costuma nascer de uma planilha, com erros de digitação. Importar metade deixa a dúvida do que entrou.

## Decisão
O arquivo inteiro é lido e validado antes de gravar. Havendo qualquer erro, nada é gravado e todos os erros são listados, com o número da linha. Sem erros, tudo é gravado em uma transação.

Patrimônio já cadastrado é erro: a importação cria, não atualiza.

A leitura é a mesma no comando e no admin, e a gravação passa pelo serviço que registra a movimentação.

## Alternativas
- **Gravar as linhas boas e listar as ruins:** ao reenviar a planilha corrigida, as boas apareceriam repetidas.
- **Parar no primeiro erro:** obriga a corrigir e reenviar uma vez por erro.
- **pandas:** dependência pesada para ler um CSV pequeno.

## Consequências
O arquivo fica inteiro na memória, por isso o limite de 5 MB na tela.

Na exportação, textos que começam como fórmula ganham um apóstrofo, para uma planilha não executar o que alguém digitou em um campo.
