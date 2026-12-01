# Fotos reais no catálogo

Para procurar imagens nos sites cadastrados ou importar novas associações de
fotos por arquivo, consulte [[fill-missing-photos]].
Os comandos trabalham somente nas lacunas, com prévia e relatório por restaurante.

## Gestão e atualização — 29/11/2026

O admin pode entrar em **Administração → Restaurantes → Somente sem foto →
Editar cadastro e fotos**. O editor funciona inclusive para cadastros sem dono.
Permite acrescentar uma URL pública direta, escolher a capa e editar informações,
endereço, horários e cardápio. A API continua exigindo dono ou administrador
para gravar. Excluir a foto usada como capa limpa essa referência e permite
que outra foto da galeria apareça como capa.

As fontes públicas foram revisadas em lote e três associações de imagem foram
conferidas manualmente. Em uma base vazia, há 194 cadastros, 154 com foto e 40
ainda sem foto confirmada. As pendências de cada estabelecimento estão em
[`../catalog/marilia-completeness.csv`](../catalog/marilia-completeness.csv).
Detalhes e comparação de cobertura em [`../catalog/README.md`](../catalog/README.md).

Após o merge do PR do backend, executar na instalação já identificada:

```bash
cd /home/ubuntu/backend
git switch main
git pull --ff-only origin main
dc() { sudo docker compose -f docker-compose.prod.yml --env-file .env.prod "$@"; }
```

Para manter um backup atual antes da atualização dos dados:

```bash
umask 077
mkdir -p "$HOME/datafood-backups"
PHOTO_BACKUP="$HOME/datafood-backups/pre-catalog-$(date -u +%Y%m%dT%H%M%SZ).dump"
dc exec -T db sh -c 'exec pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$PHOTO_BACKUP"
test -s "$PHOTO_BACKUP"
dc exec -T db pg_restore --list < "$PHOTO_BACKUP" > /dev/null
```

Continuar somente após os comandos anteriores terminarem com sucesso:

```bash
dc build web worker beat
dc up -d --no-deps --wait web worker beat
dc exec -T web python manage.py load_catalog_photos --dry-run
dc exec -T web python manage.py load_catalog
dc exec -T web python manage.py audit_catalog
dc ps
```

Não é necessário trocar o modelo, recriar banco/volumes ou reativar embeddings.
Não usar `--replace`. O frontend deve receber seu PR correspondente pela
Vercel; a animação de cartas não consome recursos adicionais na VPS.

## URLs e hospedagem

A URL precisa abrir a imagem diretamente, sem login. Uma URL de página de
Instagram ou de Google Maps não é uma URL de imagem. Fotos próprias podem ser
hospedadas em `front-end/public/restaurantes/` e publicadas pelo frontend,
usando depois a URL HTTPS desse arquivo no editor. JPG/WebP com cerca de
1200 pixels de largura atende à capa.

Não é preciso cadastrar um dono nem hospedar arquivos na VPS do backend.
O frontend consulta a galeria atual quando abre a seleção do chat; conversas
existentes também passam a mostrar a foto cadastrada. Créditos de imagens
importadas continuam visíveis na galeria.
