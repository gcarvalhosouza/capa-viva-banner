# Capa Viva — banner dinamico para o LinkedIn

Gerador de uma capa de perfil (1584x396) que se atualiza sozinha com os seus numeros de analise de dados:
linhas analisadas, datasets tratados, obras acompanhadas e projetos desenvolvidos, com variacao
periodica, mini graficos de tendencia e timestamp de atualizacao.

- **Geracao**: Python + Pillow (`capa_viva/`), sem dependencia de browser.
- **Agendamento**: GitHub Actions (`cron` a cada 6 h) gera o PNG, commita no repo e publica no Pages.
- **Publicacao no LinkedIn**: script local com Playwright (`scripts/upload_banner.py`).

## Estrutura

```
capa-viva/
├── config.toml                 # nome, titulo, cores, dimensoes, slug do LinkedIn
├── data/
│   ├── metricas.json           # as metricas exibidas (valores, formato, sparkline, meta)
│   └── historico.json          # snapshots automaticos: base das tendencias e variacoes
├── public/
│   ├── banner.png              # saida gerada (1584x396)
│   └── index.html              # pagina simples para o link da secao "Em Destaque"
├── capa_viva/                  # pacote com o gerador
│   ├── cli.py                  # comandos: generate, metrics, history
│   ├── config.py               # leitura do config.toml
│   ├── metrics.py              # modelo e formatacao das metricas
│   ├── history.py              # snapshots, deltas e series diarias
│   ├── render.py               # desenho do banner com Pillow
│   └── storage.py              # leitura/escrita atomica de JSON
├── scripts/upload_banner.py    # upload automatico da capa via Playwright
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
rodape = "Capa gerada automaticamente | metricas atualizadas a cada 6 h"

[perfil]
nome = "Guilherme"
titulo = "Engenharia de Dados | Automacao e Analise Exploratoria"
localizacao = "Brasil"
linkedin_slug = "seu-usuario"   # usado pelo upload automatico

[imagem]
largura = 1584
altura = 396
fonte = ""                       # vazio = fonte do sistema (DejaVu no CI, Segoe no Windows)
fonte_regular = ""

[cores]
fundo_inicio = "#0B1020"
fundo_fim = "#17203A"
acento = "#5EEAD4"
acento_secundario = "#818CF8"
texto = "#F8FAFC"
texto_suave = "#94A3B8"
positivo = "#4ADE80"
negativo = "#FB7185"
```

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

## GitHub Actions (geracao automatica)

1. Crie um repositorio e copie o conteudo de `capa-viva/` para a raiz dele.
2. Em **Settings > Pages**, defina **Source: GitHub Actions**.
3. `.github/workflows/atualizar-capa.yml` roda `0 */6 * * *`: gera o banner, commita `public/banner.png`
   e `data/historico.json`, e publica a pasta `public/` no GitHub Pages.
4. URL publica do banner: `https://<usuario>.github.io/<repo>/banner.png`.

O workflow nao usa secrets. Se o branch padrao tiver protecao contra push, libere o bot `github-actions[bot]`
ou troque o passo de commit por um deploy externo.

## Upload automatico da capa (local, Playwright)

```bash
python scripts/upload_banner.py --slug seu-usuario --channel chrome
```

- Na primeira execucao o navegador abre sem sessao: faca login manualmente e aguarde o redirect.
  A sessao fica em `.perfil-navegador/` (ignorada pelo git).
- O script abre `linkedin.com/in/<slug>/edit/`, injeta o PNG no campo de capa e clica em Salvar.
- Opcoes: `--dry-run` (seleciona sem salvar), `--headless`, `--profile-url`, `--timeout`,
  `--remote-url` (compara o hash com o banner remoto e pula o upload se forem iguais), `--force`.
- Evidencia do ultimo upload: `output/ultimo-upload.png`.

Agendamento local no Windows (Task Scheduler, a cada 6 h):

```bash
python C:\caminho\capa-viva\scripts\upload_banner.py --slug seu-usuario --remote-url https://<usuario>.github.io/<repo>/banner.png
```

## Alternativa sem automacao de conta

Poste na secao **Em Destaque** um card apontando para `https://<usuario>.github.io/<repo>/`
(a pagina em `public/index.html` mostra o banner). O conteudo muda sozinho a cada ciclo do Actions
e nenhum acesso a conta e Needed.

## Aviso importante

Automatizar o browser do LinkedIn pode contrariar os Termos de Servico da plataforma e acionar
verificacoes de seguranca ou bloqueios de conta. Use apenas na sua propria conta, com baixa
frequencia, e nunca automatize login, captcha ou verificacoes. A rota da secao "Em Destaque" e
totalmente dentro das regras.

## Qualidade

```bash
pytest -q
ruff check .
ruff format --check .
mypy capa_viva scripts tests
```
