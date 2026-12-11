# 0007. Permissões em um só arquivo

## Contexto
A permissão depende de quem pede, de qual chamado e da situação dele. Web e API precisam responder igual.

## Decisão
`tickets/policies.py` responde às duas perguntas: quais chamados a pessoa vê e quais ações pode fazer. A tela usa a resposta para mostrar botões; os serviços, para autorizar.

Chamado que a pessoa não pode ver devolve 404, e não 403, para não confirmar que ele existe.

## Alternativas
- **Conferir em cada view:** a regra se repete e uma hora diverge.
- **django-guardian:** grava uma permissão por pessoa e por objeto. Aqui a regra se calcula a partir da unidade e do perfil, sem gravar nada.

## Consequências
Esconder o botão não é a proteção: o serviço confere de novo. Mudar uma regra é mudar um lugar.
