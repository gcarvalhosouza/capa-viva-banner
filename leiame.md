# Capa Viva — banner dinamico para o LinkedIn

Gerador de uma capa de perfil (8K, 7680x1920, proporcao 4:1) que se atualiza sozinha no fuso de
Brasilia/SP. O modo padrao compoe o banner **sobre uma imagem da biblioteca** (`assets/imagens/` ou
catalogo `data/imagens.json`) com **camadas de texto, imagens e campos dinamicos** posicionadas por
`data/banner.json`. No modo pasta rotativa, cada atualizacao usa a proxima imagem da pasta e resolve
os campos dinamicos com os dados do momento (data/hora, metricas, projetos e metadados da imagem).

O layout legado de **timeline de projetos** (visual claro QuantON AI) continua disponivel como
fallback: basta remover `data/banner.json` para o `generate` voltar a desenhar a timeline.

- **Geracao**: Python + Pillow (`capa_viva/`), sem dependencia de browser.
- **Agendamento**: GitHub Actions (`cron` a cada 15 minutos) gera o PNG, commita no repo, publica no Pages
  e envia o banner para a capa do LinkedIn.
- **Publicacao no LinkedIn**: Playwright (`scripts/upload_banner.py`), local ou no GitHub Actions com a
  sessao do LinkedIn guardada em secret.

## Estrutura

```
capa-viva/
├── config.toml                 # nome, titulo, cores, dimensoes, slug do LinkedIn
├── data/
│   ├── banner.json             # composicao atual: fundo + camadas de texto/imagem/campos dinamicos
│   ├── banner-state.json       # cursor da rotacao de imagens da pasta
│   ├── mercado.json            # cache das cotacoes reais (dolar, euro, commodities, indices)
│   ├── imagens.json            # catalogo opcional da biblioteca (titulo/descricao por imagem)
│   ├── metricas.json           # metricas de apoio (valores, formato, sparkline, meta)
│   ├── projetos.json           # projetos da timeline (janela, offsets, progresso, cores)
│   └── historico.json          # snapshots automaticos: base das tendencias e variacoes
├── public/
│   ├── banner.png              # saida gerada (8K, 7680x1920)
│   ├── banner-info.json        # imagem usada e textos resolvidos nesta geracao
│   └── index.html              # pagina simples para o link da secao "Em Destaque"
├── editor/
│   └── index.html              # editor visual local (canvas interativo HTML/CSS/JS)
├── assets/
│   ├── imagens/                # biblioteca de imagens de fundo (pasta rotativa)
│   ├── elementos/              # imagens/emblemas para camadas sobre o fundo
│   └── fundo-padrao.png        # background padrao opcional do layout legado
├── capa_viva/                  # pacote com o gerador
│   ├── cli.py                  # comandos: generate, metrics, history
│   ├── config.py               # leitura/escrita do config.toml
│   ├── editor.py               # validacao/serializacao do layout legado
│   ├── library.py              # biblioteca de imagens, catalogo e rotacao
│   ├── market.py               # cotacoes reais: AwesomeAPI, Yahoo Finance, DCE/Sina e BCB
│   ├── overlay.py              # layout de camadas, campos dinamicos e render do banner
│   ├── projects.py             # modelo/validacao da timeline de projetos
│   ├── clock.py                # fuso horario (padrao America/Sao_Paulo, UTC-3)
│   ├── metrics.py              # modelo e formatacao das metricas
│   ├── history.py              # snapshots, deltas e series diarias
│   ├── render.py               # desenho do layout legado (timeline/cards)
│   ├── linkedin.py             # filtro/validacao da sessao do LinkedIn
│   └── storage.py              # leitura/escrita atomica de JSON
├── scripts/editor_capa.py      # servidor local do editor visual
├── scripts/upload_banner.py    # upload automatico da capa via Playwright
├── scripts/renovar_sessao_linkedin.py  # login manual + validacao da sessao
├── scripts/exportar_sessao_linkedin.py
├── tests/                      # pytest
└── .github/workflows/atualizar-capa.yml
```

## Instalacao

```bash
cd capa-viva
python -m venv .venv
.venv\Scripts\activate           # Windows
pip install -r requirements.txt
playwright install chromium      # navegador usado no upload
```

## Configuracao

`config.toml`:

```toml
rodape = "Capa gerada automaticamente | metricas atualizadas a cada hora"
fuso_horario = "America/Sao_Paulo"   # timestamp no fuso de Brasilia/SP (UTC-3)

[perfil]
nome = "Guilherme"
titulo = "Engenharia de Dados | Automacao e Analise Exploratoria"
localizacao = "Brasil"
linkedin_slug = "seu-usuario"   # usado pelo upload automatico

[imagem]
largura = 7680                   # 8K com proporcao 4:1 (o renderer escala o layout)
altura = 1920
fonte = ""                       # vazio = fonte do sistema (DejaVu no CI, Segoe no Windows)
fonte_regular = ""
fundo_imagem = "assets/fundo-padrao.png"  # vazio = apenas gradiente
fundo_opacidade = 0.88           # 0 a 1: mistura da imagem com o gradiente

[cores]
fundo_inicio = "#FFFFFF"
fundo_fim = "#F4F6F8"
acento = "#111111"
acento_secundario = "#6B7280"
texto = "#0A0A0A"
texto_suave = "#525252"
positivo = "#0F9D58"
negativo = "#D93025"
```

No layout legado de timeline, o renderer detecta automaticamente fundo claro ou escuro: com fundo
claro usa o estilo geometrico QuantON; com fundo escuro mantem os paineis translucidos e os brilhos
coloridos.

## Banner com imagem + camadas (`data/banner.json`)

O `generate` usa este modo sempre que `data/banner.json` existe. Estrutura resumida:

```json
{
  "versao": 1,
  "fundo": {
    "modo": "pasta",
    "imagem": "assets/imagens/quanton-01.png",
    "pasta": "assets/imagens",
    "ajuste": "cover",
    "posicao": "center",
    "desfoque": 0,
    "escurecer": 0.22,
    "gradiente": 0.42
  },
  "camadas": [
    {
      "id": "nome",
      "tipo": "texto",
      "texto": "{{nome}}",
      "x": 0.06, "y": 0.2, "largura": 0.55, "tamanho": 0.18,
      "peso": "bold", "cor": "#FFFFFF", "alinhamento": "left", "sombra": true
    },
    {
      "id": "emblema",
      "tipo": "imagem",
      "arquivo": "assets/elementos/emblema-quanton.png",
      "x": 0.925, "y": 0.11, "largura": 0.045, "altura": 0.18
    }
  ]
}
```

- **Fundo**: `modo: "pasta"` alterna entre as imagens da pasta/catalogo a cada `generate` (o cursor
  fica em `data/banner-state.json`); `modo: "fixa"` usa sempre `fundo.imagem`. `escurecer`,
  `gradiente`, `desfoque`, `ajuste` (`cover`/`contain`) e `posicao` controlam o tratamento da imagem.
- **Coordenadas**: `x`, `y`, `largura`, `altura`, `tamanho`, `raio` e `padding` sao fracoes
  (0 a 1) da largura/altura do banner; o mesmo layout vale para a previa 1584x396 e para o PNG 8K.
- **Camadas de texto**: `texto` aceita `{{campos}}`; opcoes `peso` (`bold`/`regular`), `cor`,
  `alinhamento`, `opacidade`, `maiusculas`, `altura_linha`, `espacamento`, `sombra` e fundo em
  pilula (`fundo`, `fundo_opacidade`, `raio`, `padding`).
- **Camadas de imagem**: arquivo dentro de `assets/` (logo, emblema, icone), com `largura`, `altura`
  (0 = automatica), `opacidade`, `x`, `y` e ajustes de cor `matiz` (-180 a 180 graus), `saturacao`
  (0 a 2), `brilho` (0.2 a 2) e `contraste` (0.2 a 2). O fundo aceita os mesmos ajustes.
  Os emblemas oficiais da QuantON ficam em `assets/elementos/quanton-logo.png` (horizontal) e
  `assets/elementos/quanton-emblema.png` (simbolo), ambos PNG com fundo transparente.
- **Campos dinamicos**: `{{nome}}`, `{{titulo}}`, `{{localizacao}}`, `{{rodape}}`, `{{saudacao}}`,
  `{{data_hora}}`, `{{data}}`, `{{hora}}`, `{{dia_semana}}`, `{{dia}}`, `{{mes}}`, `{{ano}}`,
  `{{projetos.ativos}}`, `{{projetos.total}}`, `{{projetos.progresso_medio}}`,
  `{{projetos.N.nome|etapa|progresso|ativo}}`, `{{metricas.<chave>}}`, `{{imagem.titulo}}`,
  `{{imagem.descricao}}`, `{{imagem.indice}}`, `{{imagem.total}}`, `{{imagem.arquivo}}` e os campos
  de mercado `{{mercado.<indicador>}}` (ver secao abaixo). Campos desconhecidos viram texto vazio.
- **Biblioteca**: qualquer PNG/JPG/WEBP/BMP em `assets/imagens/`; `data/imagens.json` define ordem e
  metadados (`titulo`, `descricao`) exibidos por `{{imagem.*}}`. Imagens fora do catalogo entram
  depois, em ordem alfabetica. A rotacao le somente a pasta da biblioteca configurada em
  `fundo.pasta` (`assets/imagens/` por padrao); pastas fora do repositorio nao sao lidas
  diretamente. No editor, use **Selecionar pasta do PC** (janela de pasta do navegador via
  `webkitdirectory`) ou cole o caminho completo da pasta no campo ao lado de **Importar do caminho**
  (o servidor local le a pasta direto do disco). As imagens sao copiadas (incluindo subpastas) para
  `assets/imagens/`, aceitando PNG, JPG/JPEG/JFIF, WEBP, BMP, GIF, TIFF e AVIF (ate 80 por vez,
  25 MB por arquivo; formatos sem suporte a PNG sao convertidos). Depois de importar, clique em
  **Publicar no GitHub** para que as capas sejam commitadas e passem a rotacionar no LinkedIn.
- **Saidas**: `public/banner.png` (8K, limite de 7 MB) e `public/banner-info.json` (imagem usada,
  indice/total e textos resolvidos de cada camada).
- **CLI**: `python -m capa_viva generate` avanca a rotacao e atualiza as cotacoes; use
  `--no-advance` para gerar sem mudar o cursor, `--no-refresh-market` para usar apenas o cache e
  `--banner-layout`/`--banner-state`/`--market-file` para apontar para outros arquivos.

### Dados de mercado (cotacoes reais)

O `generate` busca cotacoes reais antes de renderizar, grava o cache em `data/mercado.json` e expoe
cada indicador como campo dinamico `{{mercado.<chave>}}` (valor formatado), alem de
`{{mercado.<chave>.variacao}}`, `{{mercado.<chave>.valor}}`, `{{mercado.<chave>.unidade}}`,
`{{mercado.<chave>.nome}}`, `{{mercado.<chave>.data}}`, `{{mercado.<chave>.fonte}}`,
`{{mercado.<chave>.detalhe}}` e `{{mercado.atualizado}}`. Fontes publicas sem chave de API:

| Grupo | Indicador (`chave`) | Fonte |
| --- | --- | --- |
| Cambio | Dolar comercial (`dolar`), Euro (`euro`) | AwesomeAPI (tempo real) com fallback BCB SGS 1 / 21619 |
| Mineracao e metais | Minerio de ferro (`minerio_ferro`) | Futuro DCE (Dalian) via Sina, convertido para US$/t pelo USD/CNY do Yahoo |
| Mineracao e metais | Cobre (`cobre`), Ouro (`ouro`), Prata (`prata`), Aluminio (`aluminio`), Vale ON (`vale3`) | Yahoo Finance (HG=F, GC=F, SI=F, ALI=F, VALE3.SA) |
| Energia e logistica | Brent (`brent`), WTI (`wti`), Diesel (`diesel`), Frete maritimo (`frete_maritimo`) | Yahoo Finance (BZ=F, CL=F, HO=F, BDRY) |
| Construcao civil | Aco HRC (`aco_hrc`), INCC-M (`incc`), IGP-M (`igpm`) | Yahoo Finance (HRC=F); BCB SGS 192 e 189 (FGV) |
| Macroeconomia | IPCA mensal (`ipca`), IPCA 12 meses (`ipca_12m`) | BCB SGS 433 e 13522 (IBGE) |

- Cada indicador guarda `valor`, `variacao_pct` (variacao diaria quando existe), `data` de
  referencia, `fonte` e `stale`.
- Se uma fonte falhar, os indicadores dela sao mantidos do cache anterior com `stale: true` e o
  banner continua sendo gerado; se tudo falhar e nao houver cache, o banner e gerado sem os campos
  de mercado.
- `python -m capa_viva market refresh` atualiza o cache manualmente e `market list` mostra os
  valores; no editor, o botao **Atualizar cotacoes** dispara a mesma atualizacao.
- A previa do editor usa o cache (nao faz rede a cada alteracao), entao os valores exibidos sao os
  ultimos coletados; o GitHub Actions renova as cotacoes em cada execucao e commita
  `data/mercado.json` junto com `public/banner.png` e `public/banner-info.json`.

`data/metricas.json` — ate 4 cards aparecem no banner:

```json
{
  "metricas": [
    {
      "chave": "linhas_analisadas",
      "rotulo": "linhas de dados analisadas",
      "valor": 1285000,
      "formato": "compacto",
      "sparkline": true,
      "dias_tendencia": 7
    },
    { "chave": "datasets_tratados", "rotulo": "datasets tratados", "valor": 86, "formato": "inteiro" },
    { "chave": "obras_acompanhadas", "rotulo": "obras acompanhadas", "valor": 34, "formato": "inteiro" },
    { "chave": "projetos_desenvolvidos", "rotulo": "projetos desenvolvidos", "valor": 21, "formato": "inteiro" }
  ]
}
```

Opcoes por metrica:

| Campo | Uso |
| --- | --- |
| `formato` | `inteiro`, `compacto` (1,29 mi), `decimal`, `percentual` |
| `sparkline` | desenha a serie diaria no card |
| `dias_tendencia` | janela do percentual exibido no badge (padrao 7) |
| `meta` | valor alvo: transforma o card em barra de progresso |
| `cor` | cor de destaque do card |

## Comandos

```bash
python -m capa_viva generate                      # gera public/banner.png e registra snapshot
python -m capa_viva metrics list                  # mostra as metricas atuais
python -m capa_viva metrics set datasets_tratados 92
python -m capa_viva metrics add linhas_analisadas 125000
python -m capa_viva history                       # ultimos snapshots
```

Para integrar com o seu pipeline de dados (ETL, notebook, cron), chame no final:

```bash
python -m capa_viva metrics add linhas_analisadas "$(python -c "import pandas as pd; print(len(pd.read_parquet('dados.parquet')))")"
```

## Editor visual (sem mexer no codigo)

```bash
cd capa-viva
python scripts/editor_capa.py
```

Abre `http://127.0.0.1:8765` no navegador com:

- **Imagem de fundo**: miniaturas da biblioteca (`assets/imagens/`), envio de novas imagens para a
  pasta, **Selecionar pasta do PC** (janela de pasta do navegador) e **Importar do caminho** (campo
  para colar o caminho completo da pasta, lido direto do disco pelo servidor local), escolha entre
  **pasta rotativa** (alterna a cada atualizacao) e **imagem fixa**, alem de escurecer, gradiente de
  rodape, desfoque, ajuste (`cover`/`contain`), posicao do recorte e controles de **matiz (hue),
  saturacao, brilho e contraste**.
- **Camadas sobre a imagem**: adicionar **Texto**, **Imagem** (logo/emblema enviado para
  `assets/elementos/`) e **Campo dinamico**; lista de camadas com reordenar/remover.
- **Canvas interativo**: previa real do banner gerada pelo mesmo motor da publicacao; arraste as
  camadas sobre a imagem para posicionar e use o quadradinho da borda para redimensionar. A guia
  pontilhada no canto inferior esquerdo mostra a area coberta pela foto de perfil do LinkedIn.
- **Propriedades**: posicao, largura, opacidade, conteudo com `{{campos}}`, tamanho, peso, cor,
  alinhamento, maiusculas, altura de linha, espacamento, sombra e fundo em pilula (cor, opacidade,
  arredondamento e padding). Para camadas de imagem: arquivo, dimensoes, opacidade, matiz,
  saturacao, brilho e contraste.
- **Campos dinamicos**: lista com o valor atual de cada campo, incluindo os grupos de mercado
  (Cambio, Mineracao e metais, Energia e logistica, Construcao civil, Macroeconomia); clique para
  inserir no texto selecionado (ou criar uma camada nova). O botao **Atualizar cotacoes** busca os
  valores reais na hora e atualiza a previa.
- **Previa ao vivo**: renderizada em 1584x396 pelo mesmo `render_overlay_banner`, sem gravar no
  historico.
- **Salvar local**: grava `data/banner.json`; **Publicar no GitHub** grava, faz commit/push e dispara
  o workflow `atualizar-capa.yml` (que gera o banner 8K e atualiza o LinkedIn).

O editor usa apenas bibliotecas ja instaladas (Pillow + stdlib), roda em `127.0.0.1` e nao expoe
tokens no navegador; a publicacao usa o `git` e o `gh` autenticados na sua maquina.

### Timeline de projetos (`data/projetos.json`)

```json
{
  "dias_antes": 1,
  "dias_depois": 7,
  "projetos": [
    {
      "nome": "Pipeline de Dados",
      "etapa": "ETL",
      "inicio_offset": -1,
      "fim_offset": 3,
      "progresso": 72,
      "cor": "#5EEAD4"
    }
  ]
}
```

- `dias_antes`/`dias_depois` definem a janela exibida; o padrao e **1 dia antes e 7 dias a frente**
  (9 colunas: ontem, hoje e os proximos 7 dias).
- `inicio_offset`/`fim_offset` sao dias relativos a hoje (`-1` = ontem, `0` = hoje, `7` = +7 dias).
  Opcionalmente use datas ISO reais nos campos `inicio`/`fim` (`AAAA-MM-DD`), que tem prioridade.
- `progresso` vai de 0 a 100 e preenche a barra do projeto; `cor` e opcional (`#RRGGBB`).
- O topo do banner mostra quantos projetos estao ativos hoje, a media de progresso e um grafico
  de projetos ativos por dia em toda a janela; a tipografia e as barras sao ampliadas para manter
  destaque e leitura no tamanho reduzido em que o LinkedIn exibe a capa.

## GitHub Actions (geracao + upload no LinkedIn)

1. Crie um repositorio e copie o conteudo de `capa-viva/` para a raiz dele.
2. Em **Settings > Pages**, defina **Source: GitHub Actions**.
3. `.github/workflows/atualizar-capa.yml` roda `*/15 * * * *`: gera o banner, commita
   `public/banner.png`, `public/banner-info.json`, `data/historico.json`, `data/banner-state.json`
   (cursor da rotacao) e `data/mercado.json` (cotacoes), publica a pasta `public/` no GitHub Pages e
   executa o job `publicar-linkedin`, que envia o banner para a capa do perfil.
4. URL publica do banner: `https://<usuario>.github.io/<repo>/banner.png`.

### Agendamento externo (opcional, mais confiavel)

O cron nativo do GitHub (`schedule`) pode atrasar ou pular execucoes. Para garantir o disparo a cada
15 minutos, um servico externo de cron (ex.: cron-job.org) pode chamar a API do GitHub:

- Metodo: `POST`
- URL: `https://api.github.com/repos/gcarvalhosouza/capa-viva-banner/actions/workflows/atualizar-capa.yml/dispatches`
- Cabecalhos:
  - `Authorization: Bearer <FINE_GRAINED_PAT>`
  - `Accept: application/vnd.github+json`
  - `X-GitHub-Api-Version: 2022-11-28`
  - `User-Agent: capa-viva-cron`
  - `Content-Type: application/json`
- Corpo: `{"ref":"master"}`
- Resposta esperada: `204 No Content`

Crie um fine-grained PAT em **Settings > Developer settings > Personal access tokens > Fine-grained
tokens**, restrito ao repositorio `gcarvalhosouza/capa-viva-banner`, com permissao **Actions: Read and
write** (e Metadata: Read). Nao exponha esse token no chat nem no repositorio; cadastre-o somente no
servico de cron. O agendamento nativo do workflow pode continuar ativo como fallback.

### Configurar o secret `LINKEDIN_STORAGE_STATE`

O job `publicar-linkedin` so roda quando o secret `LINKEDIN_STORAGE_STATE` existe. Ele usa apenas
cookies do dominio `linkedin.com` (incluindo `li_at`), filtrados a partir do `storage_state.json` local:

```bash
# 1) Abra o Chrome e faca login manualmente (2FA obrigatorio e feito por voce).
#    O script so salva a sessao depois de valida-la em um contexto novo.
python scripts/renovar_sessao_linkedin.py

# 2) Valide e envie a sessao filtrada em base64 para o GitHub (nao imprime os cookies)
python scripts/exportar_sessao_linkedin.py --base64 | gh secret set LINKEDIN_STORAGE_STATE -R gcarvalhosouza/capa-viva-banner
```

O job `publicar-linkedin` roda em `windows-latest` com Chrome nativo (`--channel chrome --headless`),
executa com `--storage-state` (sem perfil persistente) e reutiliza idioma/timezone do login. Se o
secret estiver ausente, o upload e ignorado com um aviso no log, sem quebrar o workflow de geracao.

O LinkedIn rotaciona cookies durante o acesso. Por isso o job salva a sessao atualizada
(`--save-storage-state`) e, se o secret `GH_SECRETS_TOKEN` existir, reenvia o novo estado para
`LINKEDIN_STORAGE_STATE` automaticamente. Use um fine-grained PAT com permissao **Secrets: Read and
write** (e leitura de metadados) apenas neste repositorio:

```bash
gh secret set GH_SECRETS_TOKEN -R gcarvalhosouza/capa-viva-banner
```

Sem `GH_SECRETS_TOKEN`, o upload ainda funciona naquela execucao, mas o secret nao e renovado e as
execucoes seguintes podem falhar quando o cookie expirar. Para renovar manualmente, repita os passos
`renovar_sessao_linkedin.py` + `exportar_sessao_linkedin.py`.

O workflow nao imprime cookies nem o conteudo do secret. Se o branch padrao tiver protecao contra push,
libere o bot `github-actions[bot]` ou troque o passo de commit por um deploy externo.

## Upload automatico da capa (local, Playwright)

```bash
python scripts/upload_banner.py --slug seu-usuario --channel chrome
```

- Na primeira execucao o navegador abre sem sessao: faca login manualmente e aguarde o redirect.
  A sessao fica em `.perfil-navegador/` (ignorada pelo git).
- O script abre o perfil, aciona a edicao da imagem de fundo, injeta o PNG e clica em Salvar.
- Opcoes: `--dry-run` (seleciona sem salvar), `--headless`, `--profile-url`, `--timeout`,
  `--storage-state CAMINHO` (usa um storage_state filtrado em vez do perfil persistente),
  `--channel bundled` (Chromium do Playwright), `--remote-url` (compara o hash com o banner remoto e
  pula o upload se forem iguais), `--force`.
- Evidencia do ultimo upload: `output/ultimo-upload.png`.

Agendamento local no Windows (Task Scheduler, a cada 15 minutos):

```bash
python C:\caminho\capa-viva\scripts\upload_banner.py --slug seu-usuario --remote-url https://<usuario>.github.io/<repo>/banner.png
```

## Alternativa sem automacao de conta

Poste na secao **Em Destaque** um card apontando para `https://<usuario>.github.io/<repo>/`
(a pagina em `public/index.html` mostra o banner). O conteudo muda sozinho a cada ciclo do Actions
e nenhum acesso a conta e Needed.

## Aviso importante

Automatizar o browser do LinkedIn pode contrariar os Termos de Servico da plataforma e acionar
verificacoes de seguranca ou bloqueios de conta, especialmente a partir de IPs de datacenter do
GitHub Actions. Use apenas na sua propria conta, com baixa frequencia, e nunca automatize login,
captcha ou verificacoes. Se o LinkedIn bloquear/challengear a sessao, pare o job `publicar-linkedin` e
use a rota da secao "Em Destaque", que e totalmente dentro das regras. O cookie `li_at` e sensivel:
nunca commite `storage_state.json` (ele ja esta no `.gitignore`) e guarde-o somente em GitHub Secrets.

## Qualidade

```bash
pytest -q
ruff check .
ruff format --check .
mypy capa_viva scripts tests
```
