# 0015. Dados de demonstração gerados pelos próprios serviços

## Contexto
Quem avalia o projeto precisa ver a fila, o painel e o histórico com movimento, sem cadastrar nada. Os dados também alimentam as imagens do README e a demonstração on-line.

## Decisão
- O comando `seed_demo` cria uma empresa fictícia (três unidades, 25 pessoas, 33 equipamentos) e seis meses de chamados.
- Cada chamado segue um roteiro: abrir, assumir, responder, às vezes aguardar o usuário, resolver, confirmar e avaliar. Os passos rodam pelos mesmos serviços das telas, com o relógio voltado ao instante de cada um (`freezegun`). Prazos, eventos, pausas e indicadores saem como no uso real.
- Os chamados recentes param no meio do caminho, para a fila ter chamados abertos, em risco e violados.
- Semente fixa: rodar de novo num banco vazio gera os mesmos dados.
- Só roda num banco sem chamados, tudo numa transação, e não envia as pesquisas de satisfação.
- Todos os logins são `@example.com`, com a senha informada em `--password`.

## Alternativas
- **Fixtures em JSON:** datas fixas envelhecem e o painel ficaria vazio meses depois; além disso, prazos e eventos teriam de ser escritos à mão e poderiam contradizer as regras.
- **factory-boy:** gera registros soltos, sem passar pelos serviços; o histórico não fecharia com a situação.

## Consequências
- O `freezegun` passou de dependência de teste para dependência do projeto, porque o comando roda também na imagem de produção.
- Se uma regra de serviço mudar, o seed acompanha sem ajuste; se uma ação mudar de nome, o teste do seed quebra e avisa.
