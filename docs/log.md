# Log

Registro cronológico (append-only). Mais recente no topo.

## 2026-11-30 — pagamento fictício e descoberta de ofertas
- Emissão de cupom PRO por simulação explícita, assinada e vinculada à conta,
  com validade de 24 horas e flag desativada por padrão. Ver [[premium-demo]].
- Filtro de promoções no chat compartilha validade/status da vitrine pública,
  mantém refinamentos e revalida a seleção ao abrir. Ver [[conversation]].

## 2026-11-30 — scripts para completar fotos ausentes
- Busca de imagens nos sites/cardápios já vinculados, com consulta do perfil
  público WhatsMenu quando nome e endereço confirmam a unidade.
- Exportação/importação JSON por arquivo ou stdin/stdout; prévia, relatório,
  validação HTTP da imagem e proteção de fotos existentes/donos/revisões.
- Foto de produto da Rainha da Pururuca confirmada no cardápio público durante
  ensaio local. Demais lacunas dependem de fontes confirmadas. Ver [[fill-missing-photos]].

## 2026-11-29 — dados públicos, fotos revisadas e edição administrativa
- Reconsulta dos 152 cadastros turísticos: descrições, sites/redes, cardápios,
  horários completos, serviços e contatos/unidades adicionais.
- Associações revisadas de Daruma, Punta Cana e Tori Sushi; três pratos com
  preços publicados pelo Tori. Créditos preservados e nenhuma fusão por nome.
- Auditoria de cobertura por restaurante e proteção de revisões administrativas
  nas cargas seguintes. Ver [[restaurant-photos]] e `catalog/README.md`.

## 2026-11-28 — conversa sem busca automática e administração no site
- Saudação não seleciona o catálogo. Esclarecimentos usam o contexto da conversa
  sem abrir nova seleção, e o redator pode perguntar sem citar um restaurante.
- Gestão paginada de usuários/restaurantes protegida por `is_staff`, com busca,
  vínculo com dono e exclusões transacionais. Encerrar conta pela gestão também
  arquiva os restaurantes do dono e suas campanhas. Ver [[conversation-admin]].

## 2026-11-28 — catálogo real, conversa e integridade das avaliações
- Rotas de turnos/recomendações/cupom alinhadas ao front; seleção ancorada no
  catálogo, filtros persistidos, surpresa contextual e personalização consentida.
- Snapshots OSM + Turismo de Marília: carga local de 194 cadastros, 151 com capa,
  185 com endereço e 6 casos para revisão; segunda execução sem novos registros.
- Créditos de fotos e capa derivada da galeria; horários brutos publicados no
  detalhe quando não há uma representação estruturada segura.
- Encerrar conta remove avaliações e sinais, com recálculo das notas e limpeza
  dos casos legados por migração. Ver [[review-2026-11-28]].

## 2026-10-21 — sessão em cookie, paginação padrão, conversas na conta
- **Sessão do navegador em cookies HttpOnly** (`users/authentication.py`):
  tokens saem do corpo e do `localStorage`; o front só roda o refresh.
  CSRF por cabeçalho `X-Requested-With` + CORS com credenciais. API (Bearer)
  segue igual.
- **Paginação padrão em toda listagem** (`DEFAULT_PAGINATION_CLASS`);
  detalhe do restaurante troca `reviews` por `has_reviewed`; endereços
  filtram por `?entity_type=&object_id=`.
- **App `chats`**: conversas da busca na conta, apagadas ao encerrar a conta.
- Sugestão de infra do fim de semana **só para admin**; `createsuperuser`
  nasce com `role=admin`.
- 240 testes Django + 16 regressões + 6 shinzou; smoke 83/83; E2E 49/49 + 16/16.

## 2026-10-20 — revisão geral (depois das promoções)
- Corrigido: cadastrar com e-mail ou CPF de **conta encerrada** dava 500
  (validador de unicidade via manager que esconde soft-deleted; o banco
  recusava) → 400; e-mail único sem diferenciar maiúsculas; mesmo bug no
  **CNPJ** de restaurante removido → 400.
- CPF validado no servidor (dígitos verificadores, aceita máscara, `""` vira
  `null` — antes `""` colidia na coluna unique).
- Front: open redirect no `?next=` do login (`/\evil.com`), corrida no
  "carregar mais" do `/explorar`, datas `AAAA-MM-DD` mostradas um dia antes.
- Checklist de deploy: `ALLOWED_HOSTS` precisa de `localhost` (healthcheck).
- 219 testes Django + 16 regressões + 6 shinzou; smoke 67/67; E2E 48/48 + 16/16.

## 2026-10-20 — promoções por mensageiros + infra de fim de semana
- App `promotions`: dono cria a promoção no painel; envio por **Telegram**
  (bot, long polling — funciona local sem URL pública) e **e-mail**, e link
  `wa.me` pronto para o **WhatsApp** do dono. Recebe só quem favoritou **e**
  deu opt-in (consentimento próprio, com data). Agendamento (beat/min),
  envio idempotente por entrega, retomada após queda, limite por
  restaurante/dia e por pessoa/24h, descadastro por link assinado.
- `GET /api/promotions/infra-suggestion/`: projeta o pico do fim de semana
  (4 semanas + agendadas) contra a capacidade local e sugere contratar
  infra de sexta 17h a domingo 23h com custo estimado. Guia em
  [[weekend-infra]].
- `seed_demo --demo-users`: cliente demo salva o Dallas e aceita promoções.
- 36 testes novos; smoke 67/67; E2E do front 48/48 + 16/16
  (novo `final-tests/promotions.mjs` no front).

## 2026-09-28 — testes finais de integração e segurança
- Stack inteiro testado sem Docker (Postgres+pgvector, Redis, shinzou e um
  Ollama falso determinístico) com o front em navegação E2E. Ver
  `final-tests/README.md`.
- Corrigido: troca de senha e encerrar conta agora **revogam todos os
  refresh tokens** (troca de senha devolve par novo); refresh de conta
  removida dava **500** → 401; **rate limit de login burlável** trocando o
  `X-Forwarded-For` → `NUM_PROXIES` (0 dev / 1 prod); busca com `query`
  não-texto dava 500 e `limit` inválido dava 503 → 400 (query ≤ 500
  caracteres, limit 1..50); recriar horário de dia removido dava 500
  (UniqueConstraint com linha soft-deleted) → reaproveita a linha; dono
  abrindo o próprio restaurante inflava `view_count` → não conta mais;
  recompute com `user_id` não numérico → 400.
- Contrato alterado: `POST /users/<id>/change-password/` responde
  `{detail, access, refresh}`.
- `final-tests/`: 16 testes de regressão (falham no código antigo, passam
  no novo), smoke de 67 checagens contra a API rodando, `fake_ollama.py`.
- 178 testes Django + 16 regressões + 6 do shinzou verdes.

## 2026-09-24
- Integração com o frontend (repo `front-end`, Next.js 16): mocks removidos,
  todas as telas falando com esta API.
- Novas rotas: `users/me/`, `users/logout/` (blacklist de refresh),
  `restaurants/mine/`, `restaurants/taxonomies/`, `restaurants/by-slug/<slug>/`,
  `restaurants/<id>/stats/` (métricas agregadas do dono), `api/health/`.
- Contratos alterados: login e register devolvem `{access, refresh, user}`
  (register já autentica; aceita `account_type` customer|owner e
  `allow_info`); listagens/busca/favoritos devolvem cards de restaurante
  (endereço público, `is_open_now`, `is_favorited`); busca devolve `match`
  (similaridade 0-100) e responde 503 para qualquer falha do shinzou; reviews
  expõem `author_name` (só primeiro nome). Listagem com filtros
  (`q`, taxonomias, `city`, `delivery`, `ordering`).
- LGPD: `GET /users/<id>/` de terceiros não expõe mais CPF/e-mail/telefone;
  `RestaurantView` por usuário e o recompute de afinidades só com
  `allow_info`; métrica anônima `Restaurant.view_count` para o dono.
- Regras: 1 review por usuário/restaurante; dono não avalia o próprio;
  score de afinidade limitado a 0..1; criar restaurante promove customer→owner.
- Produção: `DEBUG` default False, `SECRET_KEY`/`SHINZOU_SERVICE_TOKEN`
  obrigatórios, CORS/CSRF por env, JWT 15min/7d com rotação + blacklist,
  throttle da busca (30/min), gunicorn + whitenoise, container não-root,
  `docker-compose.prod.yml` com Caddy (HTTPS automático). Ver [[deploy]].
- `seed_demo`: 9 restaurantes de Marília/SP para demonstração.
- 178 testes Django + 6 do shinzou verdes.

## 2026-06-28
- Docs: criada a wiki do projeto em `docs/` no padrão LLM Wiki (index, log,
  architecture, modules, data-model, search-rag, security, infrastructure,
  frontend, backlog).
- Handoff frontend: drf-spectacular ligado (`/api/docs/`, `/api/schema/`), 8
  APIViews anotadas com `@extend_schema`, schema 0 erros.
- Postman `postman_collection.json` reconstruído (46 requests, 6 grupos).
- `API_MAP.md` escrito na raiz.
- Nova rota `PATCH /api/users/consent/` (toggle LGPD `allow_info`) + 5 testes.

## ~2026-06 (consolidado — antes da wiki)
- Auditoria completa pré-handoff: 12 achados corrigidos (CORS, paginação,
  token_type no shinzou, connection pool + DI, isolamento de reindex, clamp de
  limite, embed→503, retenção de histórico, TOCTOU em itens, busca JWT-only,
  service token constant-time). 138 testes + 6 do shinzou verdes, pyright 0.
- LGPD: campo `User.allow_info` (default false) gateando SearchHistory.
- Celery (worker + beat) para indexação/recompute assíncronos.
- Fase RAG completa: sinais → preferências → embeddings pgvector → shinzou
  (FastAPI) → ponte Django↔shinzou. Verificado fim-a-fim.
- Apps base: users (login por email, soft delete), restaurants (+ taxonomias,
  itens, reviews, favoritos, views), address (GenericForeignKey), preferences,
  embeddings.

> Convenção: ao mudar arquitetura/escopo, adicione uma linha datada aqui.
