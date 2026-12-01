# Cupom premium da apresentação

## Pagamento simulado por conta

O link **Perfil → Meus dados → Conhecer o PRO e simular pagamento** abre `/pro`.
Escolher Pix ou cartão fictício e concluir a simulação emite um cupom para a
própria conta; não ativa o plano automaticamente. O usuário pode copiar o código
ou usar **Ativar meu PRO**. Não há gateway, cobrança, assinatura recorrente ou
coleta de dados de cartão/Pix. O total da demonstração é R$ 0,00.

Para habilitar, adicionar `PREMIUM_DEMO_CHECKOUT_ENABLED=True` ao `.env.prod`
e reconstruir/recriar os serviços. O padrão é desativado. Sem migração nova:

```bash
cd /home/ubuntu/backend
git switch main && git pull --ff-only origin main
nano .env.prod
dc() { sudo docker compose -f docker-compose.prod.yml --env-file .env.prod "$@"; }
dc build web worker beat && dc up -d --no-deps --wait web worker beat
```

Publicar o backend antes do frontend pela Vercel. Preservar as demais variáveis,
incluindo `CHAT_CATALOG_MODE=True` no ambiente que já utiliza esse fluxo.

`GET /api/users/premium/demo-checkout/` exige login e informa `enabled`.
`POST` na mesma rota recebe `{"method":"pix"}` ou `{"method":"card"}` e retorna
`code`, `expires_at` e `simulated: true`. O cupom usa assinatura com timestamp,
salt próprio, validade de 24 horas e vínculo ao ID autenticado. Cabe no campo
de 80 caracteres existente e é enviado com `Cache-Control: no-store`.
Emissão e resgate continuam com limite de 10 requisições/minuto por conta.

Desabilitar a flag impede nova emissão e resgate desses cupons; planos já
concedidos permanecem. Os cupons simulados não exigem configurar o hash global.
O resgate usa `/premium/redeem/`, não concede privilégios nem consentimento,
e repetir não duplica ou reduz o plano.

## Cupom global configurado por hash

O resgate é feito em **Perfil → Meus dados → Cupom premium**. O código não tem
limite total de usos nem prazo automático de expiração: pode ser usado por
diversas contas, e repetir na mesma conta é idempotente. Cada conta fica com
`level >= 2`; não há cobrança. Quem tem nível maior não perde esse nível.

O resgate não muda `role`, permissões administrativas, senha ou `allow_info`.
Para usar preferências no chat, a pessoa precisa autorizar a personalização em
**Privacidade** e ter sinais/preferências na própria conta.

## Configuração

O backend recebe somente o SHA-256 do código em `PREMIUM_TEST_COUPON_SHA256`.
Vazio desativa resgates do cupom global; retirar o hash não remove premium já concedido.
O código real não é versionado nem incluído no frontend.

No terminal Linux, gerar o hash de um código sem colocar o código no histórico:

```bash
read -r -s -p 'Cupom: ' premium_code; printf '\n'
printf '%s' "$premium_code" | sha256sum
unset premium_code
```

Adicionar o hash (os 64 caracteres, sem o `-` final) ao arquivo de ambiente que
alimenta o serviço web, conforme `.env.prod.example`, e recriar o serviço para
receber a variável. Não é necessária migração de banco. Manter o cupom somente
no ambiente autorizado para a apresentação; qualquer pessoa com o código e uma
conta pode resgatá-lo enquanto estiver habilitado.

## API

`POST /api/users/premium/redeem/`, autenticado, recebe `{"code": "..."}` e retorna
o próprio usuário atualizado no mesmo formato de `/api/users/me/`.
Código inválido retorna 400; resgate desabilitado retorna 503. Tentativas têm
limite de 10 por minuto por usuário, separado do login; isso não limita o número
total de usos do cupom. IDs e níveis enviados no corpo não escolhem outra conta
ou privilégio.

## Embeddings

`CHAT_MODEL=qwen3:0.6b` é o gerador de texto; `EMBEDDING_MODEL=nomic-embed-text`
continua sendo o modelo de vetores. Trocar somente o gerador não invalida vetores.
O fluxo conversacional usa SQL/filtros e não depende de embeddings. Na VPS
pequena, manter `SEMANTIC_SEARCH_ENABLED=False` em todos os processos evita
indexação agendada e carregamento do modelo de embeddings durante a demonstração.
Se a busca vetorial for reativada, novos restaurantes precisam ser indexados;
trocar o modelo de embeddings exige refazer vetores compatíveis, incluindo a
dimensão do índice quando aplicável.
