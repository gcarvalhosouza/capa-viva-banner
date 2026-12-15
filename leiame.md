# Capa Viva — banner dinamico para o LinkedIn

Gerador de uma capa de perfil (8K, 7680x1920, proporcao 4:1) que se atualiza sozinha no fuso de
Brasilia/SP. O layout atual e uma **timeline de projetos** mostrando de **1 dia antes de hoje ate
7 dias a frente**, com barras de periodo/progresso e um grafico de projetos ativos por dia.
O visual padrao e claro e geometrico (estilo QuantON AI, fundo branco com malha de nos e linhas
conectadas) e o canto inferior esquerdo fica
reservado para a foto de perfil do LinkedIn, sem sobrepor informacoes.

- **Geracao**: Python + Pillow (`capa_viva/`), sem dependencia de browser.
- **Agendamento**: GitHub Actions (`cron` a cada hora) gera o PNG, commita no repo, publica no Pages
  e envia o banner para a capa do LinkedIn.
- **Publicacao no LinkedIn**: Playwright (`scripts/upload_banner.py`), local ou no GitHub Actions com a
  sessao do LinkedIn guardada em secret.

## Estrutura

```
capa-viva/
├── config.toml                 # nome, titulo, cores, dimensoes, slug do LinkedIn
├── data/
│   ├── metricas.json           # metricas de apoio (valores, formato, sparkline, meta)
│   ├── projetos.json           # projetos da timeline (janela, offsets, progresso, cores)
│   └── historico.json          # snapshots automaticos: base das tendencias e variacoes
├── public/
│   ├── banner.png              # saida gerada (8K, 7680x1920)
│   └── index.html              # pagina simples para o link da secao "Em Destaque"
├── editor/
│   └── index.html              # editor visual local (HTML/CSS/JS)
├── assets/
│   └── fundo-padrao.png        # background padrao opcional do banner
├── capa_viva/                  # pacote com o gerador
│   ├── cli.py                  # comandos: generate, metrics, history
│   ├── config.py               # leitura/escrita do config.toml
│   ├── editor.py               # validacao/serializacao do editor visual
│   ├── projects.py             # modelo/validacao da timeline de projetos
│   ├── clock.py                # fuso horario (padrao America/Sao_Paulo, UTC-3)
│   ├── metrics.py              # modelo e formatacao das metricas
│   ├── history.py              # snapshots, deltas e series diarias
│   ├── render.py               # desenho do banner com Pillow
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

O renderer detecta automaticamente fundo claro ou escuro: com fundo claro usa o estilo geometrico
QuantON (paineis brancos com cantos chanfrados, nos circulares, linhas conectadas, destaque preto,
indicadores grandes no topo e grafico de rede por dia); com fundo escuro mantem os paineis
translucidos e os brilhos coloridos.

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

- **Perfil e rodape**: nome, titulo, localizacao, slug, fuso horario (padrao `America/Sao_Paulo`,
  UTC-3), e texto do rodape.
- **Cores e estilo**: 8 cores editaveis + presets (QuantON AI (branco) como padrao, Noturno, Aurora, Oceano, Sunset, Grafite, Papel).
- **Background**: usar/remover o background padrao (`assets/fundo-padrao.png`, branco com malha
  geometrica de nos estilo QuantON AI), enviar uma imagem propria (salva em `assets/fundo.png`) e
  ajustar a opacidade da mistura com o gradiente.
- **Timeline de projetos**: janela configuravel (padrao **1 dia antes e 7 dias a frente**) e lista de
  projetos com nome, etapa, inicio/fim em dias relativos a hoje (`-1` = ontem, `0` = hoje), progresso
  e cor. Apenas os 4 primeiros projetos aparecem na timeline. No layout de timeline, o painel e o
  rodape comecam apos a area reservada da foto de perfil do LinkedIn (canto inferior esquerdo).
- **Dimensoes e fontes**: largura, altura, presets HD/QHD/4K/8K e caminhos de fontes `.ttf` opcionais.
  O padrao e **8K (7680 x 1920, proporcao 4:1)**; o layout e desenhado em alta resolucao real
  (fontes, cards, linhas e brilhos escalados) e o PNG e otimizado para ficar **abaixo de 7 MB**
  (se necessario, o renderer reduz gradualmente a resolucao mantendo a proporcao).
- **Indicadores (metricas de apoio)**: continuam editaveis e salvos em `data/metricas.json`; o layout
  atual em timeline usa `data/projetos.json`.
- **Previa ao vivo**: gerada pelo mesmo `capa_viva.render`, sem gravar no historico.
- **Salvar local**: grava `config.toml`, `data/metricas.json`, `data/projetos.json` e `assets/`.
- **Publicar no GitHub**: grava os arquivos, faz commit/push e dispara o workflow
  `atualizar-capa.yml` (que gera o banner e atualiza o LinkedIn).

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
3. `.github/workflows/atualizar-capa.yml` roda `0 * * * *`: gera o banner, commita `public/banner.png`
   e `data/historico.json`, publica a pasta `public/` no GitHub Pages e executa o job
   `publicar-linkedin`, que envia o banner para a capa do perfil.
4. URL publica do banner: `https://<usuario>.github.io/<repo>/banner.png`.

### Agendamento externo (opcional, mais confiavel)

O cron nativo do GitHub (`schedule`) pode atrasar ou pular execucoes. Para garantir o disparo de
hora em hora, um servico externo de cron (ex.: cron-job.org) pode chamar a API do GitHub:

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

Agendamento local no Windows (Task Scheduler, a cada hora):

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
