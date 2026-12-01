# Index

Catálogo da wiki do DataFood. Backend Django/DRF de descoberta de restaurantes
com busca semântica (RAG).

## Base — estrutura do projeto
- [[architecture]] — visão geral, serviços, fluxo de request.
- [[modules]] — apps Django + serviço shinzou, arquivo por arquivo.
- [[data-model]] — modelos, relações, soft delete, sinais.
- [[search-rag]] — pipeline de busca semântica fim-a-fim.
- [[security]] — JWT, permissões, CORS, throttle, LGPD.
- [[infrastructure]] — Docker, serviços, portas, env.
- [[deploy]] — colocar em produção (compose prod + Caddy/HTTPS).
- [[promotions]] — promoções por Telegram, e-mail e WhatsApp.
- [[weekend-infra]] — quando e como contratar infra só no fim de semana.
- [[fill-missing-photos]] — buscar e importar fotos somente para cadastros sem imagem.

## Contrato da API
- [../API_MAP.md](../API_MAP.md) — mapa narrativo de rotas + acesso.
- Swagger UI: `http://localhost:8000/api/docs/` (gerado do código).
- Postman: [../postman_collection.json](../postman_collection.json).

## Frontend
- [[frontend]] — páginas recomendadas, features, rotas, acesso.
  Padrões do front em `front-end/docs/`.

## Testes finais
- `../final-tests/README.md` — como rodar o stack sem Docker, regressões de
  segurança, smoke contra a API e os achados da rodada de 2026-09-28.

## Planejamento
- [[conversation-admin]] — correção de saudações e gestão de contas/restaurantes no site.
- [[update-vps-2026-11-28]] — sequência de atualização da VPS com backup.
- [[review-2026-11-28]] — correções de UX/API, carga real, migrações e verificação.
- [[backlog]] — próximos passos.
- [[log]] — registro cronológico.

## Categorias rápidas
| Quero entender... | Vá para |
|---|---|
| Como o sistema se divide em serviços | [[architecture]] |
| O que cada app/arquivo faz | [[modules]] |
| As tabelas e como se relacionam | [[data-model]] |
| Como a busca por IA funciona | [[search-rag]] |
| Como autenticação/permissão funcionam | [[security]] |
| Como subir o ambiente | [[infrastructure]] |
| Que telas o front precisa | [[frontend]] |
| Como as promoções chegam aos clientes | [[promotions]] |
| Se preciso de servidor no fim de semana | [[weekend-infra]] |
