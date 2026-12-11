# 0005. Templates do Django, HTMX e Bootstrap

## Contexto
É uma ferramenta interna, de listas e formulários, com poucas interações sem recarregar a página.

## Decisão
Templates do Django, Bootstrap 5 com tema próprio e HTMX a partir da tela de chamados.

## Alternativas
- **React:** exigiria um segundo projeto, com build e autenticação separada, sem ganho para esse tipo de tela.
- **Tailwind:** pede uma etapa de build do CSS.

## Consequências
Um projeto só e nenhum build de front-end. O Bootstrap fica no repositório, então a página não depende de CDN.
