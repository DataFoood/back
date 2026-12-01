# Completar restaurantes sem foto

Os comandos consultam o banco atual, sem depender das contagens do CSV versionado.
Consideram sem foto somente cadastros sem capa **e sem imagem ativa na galeria**.
Nunca substituem fotos existentes, nem alteram descrição, endereço, cardápio,
contato ou horários. Cadastros de donos, demos, removidos e revisões administrativas
são preservados. Não há migração, chave de API ou modelo de IA adicional.

## Atualizar a instalação

Depois que a alteração estiver na main, na VPS:

```bash
cd /home/ubuntu/backend
git switch main && git pull --ff-only origin main
dc() { sudo docker compose -f docker-compose.prod.yml --env-file .env.prod "$@"; }
dc build web worker beat && dc up -d --no-deps --wait web worker beat
```

## Buscar nos links já cadastrados

Primeiro, consultar e validar sem gravar:

```bash
dc exec -T web python manage.py fill_restaurant_photos --from-websites --dry-run
```

Para gravar as fotos encontradas:

```bash
dc exec -T web python manage.py fill_restaurant_photos --from-websites
dc exec -T web python manage.py audit_catalog
```

A busca lê `og:image` de `website` e `menu_url` já vinculados ao estabelecimento.
Para links WhatsMenu, consulta também o perfil público usado pelo próprio
cardápio e seleciona uma foto de produto. Exige o mesmo slug da fonte e a
correspondência de nome, rua, número e cidade com o cadastro; sem essa evidência,
não aplica a imagem. Não precisa executar JavaScript nem instalar navegador na VPS.
Se o site falhar ou só tiver logo/placeholder identificável pela URL, tenta o
cardápio. Redes sociais são ignoradas. Não pesquisa por nome, não combina filiais
e não usa imagens genéricas. Uma imagem de produto pode ser a imagem publicada
pelo cardápio; não se presume que seja foto da fachada. A classificação de
logos/placeholders é limitada ao nome do arquivo; confira o resultado no site.

Cada imagem é consultada antes da gravação: HTTP bem-sucedido, tipo suportado e
assinatura de JPEG, PNG, WebP, GIF ou AVIF. Redirecionamentos passam pela mesma
checagem de HTTPS/endereço público. Falhas ficam no relatório e não interrompem
os outros restaurantes. Os bytes da imagem não são armazenados na VPS.

A execução é sequencial, com espera entre cadastros, timeout de oito segundos
por operação HTTP e até quatro destinos por consulta. Uma execução pode levar
alguns minutos. Ela informa progresso a cada restaurante.

Opções para limitar ou investigar uma execução:

```bash
dc exec -T web python manage.py fill_restaurant_photos --from-websites --limit 10 --dry-run
dc exec -T web python manage.py fill_restaurant_photos --from-websites --slug osm-way-1320095435 --dry-run
dc exec -T web python manage.py fill_restaurant_photos --from-websites --allow-host instadelivery.com.br --dry-run
dc exec -T web python manage.py fill_restaurant_photos --from-websites --report /tmp/photo-fill-report.json
```

`--allow-host` restringe a busca a hosts exatos; pode ser repetido para autorizar
um redirecionamento conhecido. Sem a opção, cada site permite somente o próprio
host e sua variante com/sem `www`. O relatório é gravado **dentro do container**.
Por padrão, cada execução processa até 100 cadastros; `--limit` aceita 1 a 500.
As falhas são contabilizadas em `failed`; consulte também o relatório. O código
de saída zero significa que o lote terminou, não que todas as imagens foram achadas.

## Completar os locais sem site ou com imagem ausente

Exporte uma lista editável para o diretório atual **do host**:

```bash
dc exec -T web python manage.py export_missing_photos --output - > missing-photos.json
```

O JSON contém slug, nome esperado, endereço, links de origem e campos em branco.
Para cada foto confirmada, preencha `image_url` com uma URL HTTPS direta,
`source_url` com a página de origem, `attribution` com o crédito e `evidence` com
a evidência de que é a mesma unidade, como rua e número. `license` é opcional;
deixe vazio se a fonte não declarar uma licença. As condições de reutilização
continuam dependendo da fonte. Registros sem `image_url` são ignorados.

Formato de uma entrada (URLs ilustrativas, não são fotos para importar):

```json
{
  "version": 1,
  "photos": [{
    "slug": "slug-copiado-da-exportacao",
    "expected_name": "Nome exato copiado da exportação",
    "image_url": "https://site-do-restaurante.example/fotos/salao.jpg",
    "source_url": "https://site-do-restaurante.example/unidade-marilia",
    "attribution": "Foto publicada pelo estabelecimento",
    "license": "",
    "evidence": "A página identifica a mesma rua, número e unidade de Marília."
  }]
}
```

Importe do host, sem copiar o arquivo para dentro do container:

```bash
dc exec -T web python manage.py fill_restaurant_photos --file - --dry-run < missing-photos.json
dc exec -T web python manage.py fill_restaurant_photos --file - < missing-photos.json
dc exec -T web python manage.py audit_catalog
```

O arquivo é validado inteiro antes de qualquer gravação. Até 500 entradas por
arquivo, sem slugs duplicados; use `--slug` para selecionar uma unidade. Nome e
slug são conferidos contra o cadastro atual. O comando verifica novamente as
proteções depois da consulta HTTP e grava foto, capa e procedência em uma
transação por restaurante. Repetir a execução não duplica imagens.

Resultados: `added` = foto gravada; `would_add` = prévia válida; `existing` = já
tem foto; `protected` = dono/demo/revisão; `removed`, `renamed` e `missing` =
cadastro mudou; `no_image` = não há foto no arquivo ou nos links consultados;
`failed` = erro de rede ou conteúdo inválido. Sem fonte confirmada, o local
continua com a ilustração identificada. O preenchimento automático não garante
cobertura de todos os restaurantes sem foto.

## Ensaio local do catálogo

No catálogo versionado com 194 cadastros, os metadados HTML sozinhos não
forneceram candidatos para os 40 sem foto. A consulta pública do WhatsMenu
confirmou Rainha da Pururuca, Rua Bahia, 675, Marília, e forneceu uma foto de
torresmo do próprio cardápio. O script valida os dados atuais novamente em cada
execução. A aplicação no banco local resultou em 155 de 194 cadastros com foto
e 39 ainda sem imagem. Repetir a execução não acrescentou outra foto.
Esse ensaio local não alterou a VPS.

O [cardápio de Rock Way](https://instadelivery.com.br/rockway) informa encerramento das atividades. Não foi criada
associação de foto para esse cadastro; a situação do estabelecimento precisa
de revisão própria. Os demais locais sem fonte confirmada continuam pendentes.
