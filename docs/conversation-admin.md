# Conversa e administração — 28/11/2026

## Correção do chat no modo catálogo

O caso reportado `Boa tarde! Tudo bem?` disparava a seleção dos 197 locais.
Com `CHAT_CATALOG_MODE=True`, saudações, agradecimentos, dúvidas e pedidos
sobre o funcionamento agora recebem respostas sem cards, contagem ou botão
de recomendações. Os filtros anteriores permanecem na conversa. Saudações
com um pedido junto (`Boa tarde! Quero pizza`) continuam buscando normalmente.
Somente turnos com seleção são guardados no histórico de pesquisas consentido.

O redator opcional usa mensagens anteriores com seus papéis de usuário e
assistente, os fatos de até dois restaurantes e gostos autorizados. Pode fazer
uma pergunta de esclarecimento sem citar um restaurante. Repetições do usuário,
respostas repetidas, pedido de cidade já informada e indicações fora dos candidatos
são rejeitados em favor da resposta de apoio. Ocasiões como aniversário recebem
uma pergunta sobre o ambiente quando o modelo não reconhece a ocasião.
`reply_source` informa `conversation`, `generated` ou `fallback` para diagnóstico.

O catálogo segue independente do Ollama. `CHAT_GENERATION_ENABLED=False` usa
as respostas de apoio; PRO ordena por gostos consentidos e não liga um modelo
diferente. Para escrita generativa, são necessários `True`, um modelo disponível
e Ollama acessível. O redator do modo catálogo usa contexto 1024, saída máxima
160 tokens, uma thread e thinking desativado.

## Gestão no site

`/administracao` permite buscar contas por nome/e-mail, abrir os restaurantes de
um dono, buscar restaurantes pelo nome/dono e remover uma conta ou restaurante.
Listagens paginadas, com confirmação antes de excluir. O acesso depende de
`is_staff=True`; o texto `role=admin` isolado não concede permissão. Esse indicador
é devolvido no perfil próprio e não pode ser alterado pelo cliente.

| Método | Rota | Comportamento |
|---|---|---|
| GET | `/api/management/users/?q=&role=` | Contas ativas no manager, quantidade de restaurantes e `can_delete` |
| GET | `/api/management/restaurants/?q=&owner=` | Restaurantes e vínculo com o dono, inclusive cadastros sem dono |
| DELETE | `/api/management/users/<id>/` | Encerra conta, revoga sessões, remove comentários/sinais/conversas e retira os restaurantes do catálogo |
| DELETE | `/api/management/restaurants/<id>/` | Retira o restaurante do catálogo e cancela campanhas vinculadas |

Todas as rotas verificam `IsAdminUser` no servidor. Busca limitada a 120
caracteres; paginação padrão da API. Exclusões são transacionais e usam o
arquivamento existente, preservando os registros de auditoria. Campanhas
arquivadas não entram nos próximos envios; mensagens já entregues continuam
nos canais dos destinatários. O administrador não remove a si mesmo nesta
página. Só superusuário pode remover outra conta com acesso à administração.

## Atualização da instalação existente

Após o merge e deploy do backend, publicar o frontend correspondente. Não há
migração nova nem necessidade de carregar o catálogo outra vez nesta entrega.
Na VPS já identificada:

```bash
cd /home/ubuntu/backend
git switch main
git pull --ff-only origin main
nano .env.prod
```

Conferir, preservando as demais variáveis:

```dotenv
CHAT_CATALOG_MODE=True
CHAT_GENERATION_ENABLED=True
CHAT_MODEL=qwen3:0.6b
```

```bash
dc() { sudo docker compose -f docker-compose.prod.yml --env-file .env.prod "$@"; }
dc exec -T ollama ollama list
dc build web worker beat
dc up -d --no-deps --wait web worker beat
dc exec -T web python manage.py shell -c 'from django.conf import settings; print({"catalogo": settings.CHAT_CATALOG_MODE, "geracao": settings.CHAT_GENERATION_ENABLED, "modelo": settings.CHAT_MODEL})'
```

Para criar uma conta administrativa, caso ainda não exista:

```bash
dc exec web python manage.py createsuperuser
```

Para conceder acesso à conta existente escolhida pelo responsável, abrir
`dc exec web python manage.py shell` e usar o e-mail correto:

```python
from users.models import User
user = User.objects.get(email="SEU_EMAIL")
user.is_staff = True
user.role = User.Role.ADMIN
user.save(update_fields=["is_staff", "role"])
```

Reabrir o site para atualizar o perfil. Conferir a saudação sem recomendações,
depois `Quero pizza em Marília` → `Estou em dúvida` → `Me surpreenda`. Na área
administrativa, usar uma conta de teste para conferir a confirmação e o efeito
nos seus restaurantes. O comando antigo `probe_chat` mede o fluxo legado;
estas mudanças são do modo catálogo.

## Evidência e limites

Testes Django cobrem a frase reportada, continuidade dos filtros, esclarecimento,
repetições do modelo, consentimento, isolamento, permissões e efeitos da exclusão.
O navegador cobre busca, paginação, vínculo com dono, cancelamento, erro e sucesso
na exclusão, navegação e layout em 320/390/768/1024/1440 px.
Ensaio adicional com Django e PostgreSQL locais isolados confirmou cookies reais,
exclusão do dono e dos restaurantes, login recusado após encerramento e saudação
sem cards. Nenhum desses ensaios altera a VPS.

O `qwen3:0.6b` real foi ensaiado localmente. Ele ainda pode repetir a resposta
anterior ou ignorar a ocasião; os validadores e respostas de apoio tratam os
casos observados. Isso não equivale à fluência de um modelo maior. Latência e
consumo precisam ser medidos na VPS, pois a máquina local é diferente.
