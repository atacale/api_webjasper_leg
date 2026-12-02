# Envio diário Winthor → WebJasper — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Serviço Docker que, toda madrugada, lê fornecedores, produtos e vendas de D-1 no Winthor e envia para a API da WebJasper.

**Architecture:** Pacote Python `app/` com cinco peças de responsabilidade única: montagem de registros (funções puras), cliente HTTP da WebJasper, leitura do Oracle, estado dos dias enviados e o ciclo que une tudo. Dois pontos de entrada: `cli` (envio manual) e `servico` (laço agendado + `/health`).

**Tech Stack:** Python 3.12 (imagem Docker), `oracledb` em modo thick + Oracle Instant Client, `httpx`, `tzdata`, `pytest`. Sem framework web: o `/health` usa `http.server` da biblioteca padrão.

**Spec:** `docs/2026-12-02-envio-webjasper-desenho.md`

## Global Constraints

- Oracle: somente `SELECT`. Nenhum comando de escrita, em nenhuma circunstância.
- Oracle 11.2.0.4: `oracledb.init_oracle_client(lib_dir=os.getenv("ORACLE_CLIENT_DIR"))` antes de conectar; `conn.call_timeout = 300_000`.
- API base: `https://api.webjasper.com.br`. Máximo de 3.000 registros por requisição.
- Lojas enviadas: `LOJAS=1,2,5,6,8`. Validades ficam fora desta versão.
- `SIMULAR=true` é o padrão. Em simulação nenhum POST de dados é feito; autenticação e `GET /lojas` acontecem.
- O primeiro envio real não faz parte deste plano: depende de aval explícito do Carlos.
- Segredos só no `.env`, nunca em log, teste ou arquivo versionado.
- Horário: `HORARIO_ENVIO=05:00` no fuso `America/Rio_Branco`.
- A pasta não é um repositório Git; não há passos de commit. Se o Carlos pedir um repositório, cada tarefa vira um commit.
- Textos de log e mensagens em português.

## Review Focus

1. Venda com quantidade ou valor zero (bonificação, troca): margem e preço médio não podem dividir por zero; o registro vai com 0 nesses campos. → Tarefa 1.
2. EAN curto ou ausente (`CODAUXILIAR` é NUMBER; códigos de balança têm poucos dígitos; nulo ou 0 existe): EAN vai como texto de dígitos, sem notação científica; produto sem EAN é descartado e contado. → Tarefa 1.
3. API responde HTTP 200 com corpo de erro ou corpo que não é JSON: conta como falha do lote e entra na regra de novas tentativas, não como sucesso. → Tarefa 2.
4. Loja listada em `LOJAS` que não existe em `/lojas` da WebJasper (ou vice-versa): o ciclo segue com as demais e registra aviso; não derruba o envio. → Tarefa 5.
5. Dia sem movimento (feriado, loja fechada): zero registros é sucesso, nenhum POST é feito e o dia conta como enviado. → Tarefa 5.

---

## Estrutura de arquivos

```
webjasper-envio/
  Dockerfile  docker-compose.yml  requirements.txt  requirements-dev.txt
  .env.example  .gitignore  README.md
  app/
    __init__.py
    config.py      # lê o ambiente → Config
    registros.py   # linhas do banco → registros da API (funções puras)
    webjasper.py   # cliente HTTP: auth, lojas, envio em lotes, novas tentativas
    winthor.py     # conexão Oracle e as três consultas
    sql/fornecedores.sql  sql/produtos.sql  sql/vendas.sql
    estado.py      # último dia enviado por tipo (arquivo JSON em volume)
    ciclo.py       # orquestra um dia; simulação
    cli.py         # python -m app.cli
    servico.py     # laço agendado + /health
  tests/
    test_registros.py  test_webjasper.py  test_estado.py  test_ciclo.py  test_config.py
```

Tipos compartilhados (definidos em `app/registros.py`): `TIPOS = ("fornecedores", "produtos", "vendas")`.

---

### Task 1: Esqueleto, configuração e montagem de registros

**Files:**
- Create: `requirements.txt` (`oracledb>=2.0`, `httpx>=0.27`, `tzdata`), `requirements-dev.txt` (`-r requirements.txt`, `pytest`), `.gitignore` (`.env`, `saida/`, `dados/`, `__pycache__/`), `.env.example`, `app/__init__.py`, `app/config.py`, `app/registros.py`
- Test: `tests/test_config.py`, `tests/test_registros.py`

**Interfaces:**
- Produces:
  - `config.Config` (dataclass congelada): `oracle_user, oracle_password, oracle_dsn, oracle_client_dir: str|None, wj_cnpj, wj_usuario, wj_senha, lojas: tuple[str, ...], horario: datetime.time, simular: bool, dir_saida: Path, dir_dados: Path`
  - `config.carregar(env: Mapping[str, str] = os.environ) -> Config` — levanta `ValueError` citando o nome da variável obrigatória ausente.
  - `registros.montar_fornecedor(linha: dict) -> dict | None`
  - `registros.montar_produto(linha: dict, nome_loja: str) -> dict | None`
  - `registros.montar_venda(linha: dict, nome_loja: str, filial: str, dia: date) -> dict`
  - `registros.id_venda(dia: date, filial: str, codprod: int) -> int`
  - `registros.TIPOS`
  - As chaves de `linha` são os nomes de coluna das consultas da Tarefa 3, em minúsculas.

`.env.example` (valores vazios para segredos):
`ORACLE_USER, ORACLE_PASSWORD, ORACLE_DSN, WEBJASPER_CNPJ, WEBJASPER_USUARIO, WEBJASPER_SENHA, LOJAS=1,2,5,6,8, HORARIO_ENVIO=05:00, SIMULAR=true`.
`ORACLE_CLIENT_DIR`, `DIR_SAIDA` (padrão `saida`) e `DIR_DADOS` (padrão `dados`) são opcionais.

- [ ] **Step 1: Escrever os testes que falham**

```python
# tests/test_config.py
BASE = {"ORACLE_USER": "u", "ORACLE_PASSWORD": "p", "ORACLE_DSN": "h:1521/WINT",
        "WEBJASPER_CNPJ": "26554435000171", "WEBJASPER_USUARIO": "x", "WEBJASPER_SENHA": "y"}

def test_padroes():
    c = carregar(BASE)
    assert c.lojas == ("1", "2", "5", "6", "8")
    assert c.horario == time(5, 0)
    assert c.simular is True

def test_simular_false_e_lojas():
    c = carregar({**BASE, "SIMULAR": "false", "LOJAS": " 1, 10 ", "HORARIO_ENVIO": "04:30"})
    assert (c.simular, c.lojas, c.horario) == (False, ("1", "10"), time(4, 30))

def test_obrigatoria_ausente():
    with pytest.raises(ValueError, match="WEBJASPER_SENHA"):
        carregar({k: v for k, v in BASE.items() if k != "WEBJASPER_SENHA"})
```

```python
# tests/test_registros.py
DIA = date(2026, 12, 1)

def test_id_venda():
    assert id_venda(DIA, "1", 117622) == 261201010117622
    assert id_venda(DIA, "10", 3) == 261201100000003

def test_id_venda_fora_da_faixa():
    with pytest.raises(ValueError):
        id_venda(DIA, "1", 10_000_000)
    with pytest.raises(ValueError):
        id_venda(DIA, "100", 1)

LINHA_PROD = dict(codprod=3, ean=7896089011982, descricao="CAFE PILAO 250G TRAD",
    alturam3=12.0, larguram3=14.0, comprimentom3=20.5, pesoliq=0.255,
    secao="MERCEARIA", subsecao="SECA", categoria="COMMODITIES", subcategoria="CAFE ALMOFADA",
    custofin=15.493, pvenda=18.89, pvendaatac=None, qtestger=23.0,
    dtcadastro=datetime(2011, 8, 23), cgc="12.345.678/0001-45",
    dtexclusao=None, dtinativo=None, prazoval=365)

def test_produto_completo():
    assert montar_produto(LINHA_PROD, "LOJA 01") == {
        "id_produto": 3, "ean": "7896089011982", "descricao": "CAFE PILAO 250G TRAD",
        "altura": 12.0, "largura": 14.0, "comprimento": 20.5, "peso": 0.255,
        "categoria": "COMMODITIES", "secao": "MERCEARIA", "subsecao": "SECA",
        "grupo": "COMMODITIES", "subgrupo": "CAFE ALMOFADA",
        "custo": 15.493, "preco_venda": 18.89, "preco_venda_atacado": 0,
        "margem": 17.98, "estoque": 23.0, "data_registro_produto": "2011-08-23",
        "cnpj_cpf_fornecedores": "12345678000145", "usuario_webjasper": "LOJA 01",
        "ativo": 1, "controla_validade": 1}

@pytest.mark.parametrize("ean", [None, 0])
def test_produto_sem_ean_e_descartado(ean):
    assert montar_produto({**LINHA_PROD, "ean": ean}, "LOJA 01") is None

def test_produto_ean_curto_vira_texto():
    assert montar_produto({**LINHA_PROD, "ean": 78930193.0}, "L")["ean"] == "78930193"

def test_produto_inativo_e_campos_vazios():
    r = montar_produto({**LINHA_PROD, "dtexclusao": datetime(2026, 11, 1), "alturam3": None,
                        "pvenda": 0, "prazoval": None, "cgc": None, "dtcadastro": None}, "L")
    assert (r["ativo"], r["altura"], r["margem"], r["controla_validade"]) == (0, 0, 0, 0)
    assert (r["cnpj_cpf_fornecedores"], r["data_registro_produto"]) == ("", "")

def test_produto_embalagem_inativa():
    assert montar_produto({**LINHA_PROD, "dtinativo": datetime(2026, 11, 1)}, "L")["ativo"] == 0

def test_venda():
    linha = dict(codprod=117622, qt=3.0, venda=10.17, custo_total=7.27, pvendaatac=None)
    assert montar_venda(linha, "LOJA 01", "1", DIA) == {
        "id": 261201010117622, "id_produto": 117622, "qtd_vendida": 3.0, "venda_rs": 10.17,
        "margem": 28.52, "custo": 2.4233, "preco_venda": 3.39, "preco_venda_atacado": 0,
        "usuario_webjasper": "LOJA 01", "data_registro_venda": "2026-12-01"}

def test_venda_zerada_nao_divide_por_zero():
    r = montar_venda(dict(codprod=1, qt=0, venda=0, custo_total=0, pvendaatac=None), "L", "1", DIA)
    assert (r["margem"], r["custo"], r["preco_venda"]) == (0, 0, 0)

def test_fornecedor():
    assert montar_fornecedor(dict(codfornec=4760, fornecedor=" ACME LTDA ", cgc="12.345.678/0001-45")) == {
        "id": "4760", "fornecedor": "ACME LTDA", "cnpj_cpf_fornecedor": "12345678000145"}

def test_fornecedor_sem_documento_e_descartado():
    assert montar_fornecedor(dict(codfornec=1, fornecedor="X", cgc=None)) is None
```

- [ ] **Step 2: Rodar e ver falhar** — `python -m pytest tests/test_config.py tests/test_registros.py -q` → erros de importação.

- [ ] **Step 3: Implementar `app/config.py` e `app/registros.py`** com as assinaturas acima.

Regras que os testes não fixam por completo: valores monetários e margem arredondados a 2 casas, custo unitário a 4; margem = (preço − custo) ÷ preço × 100, e 0 quando o preço é 0; `SIMULAR` é falso apenas para `false`, `0`, `nao`, `não`, `no` (sem diferenciar maiúsculas); documentos ficam só com dígitos.

- [ ] **Step 4: Rodar e ver passar** — mesmo comando → todos passam.

---

### Task 2: Cliente da WebJasper

**Files:**
- Create: `app/webjasper.py`
- Test: `tests/test_webjasper.py`

**Interfaces:**
- Produces:
  - `class ErroWebJasper(Exception)`
  - `@dataclass class ResultadoEnvio: registros: int; lotes: int; inseridos: int; atualizados: int`
  - `class ClienteWebJasper(cnpj: str, usuario: str, senha: str, transport: httpx.BaseTransport | None = None, espera: Callable[[float], None] = time.sleep)`
    - `.autenticar() -> None`
    - `.listar_lojas() -> dict[str, str]` — `cod_interno` → nome da loja
    - `.enviar(tipo: str, itens: list[dict]) -> ResultadoEnvio`
  - `fatiar(itens: list, tamanho: int = 3000) -> Iterator[list]`

Contrato HTTP (da documentação):
- `POST /auth/{cnpj}` corpo `{"usuario":…, "senha":…}` → `{"token": "…"}`.
- `GET /lojas/{cnpj}` com `Authorization: Bearer <token>` → `{"dados": [{"loja": "LOJA 01", "cod_interno": "1"}, …]}`.
- `POST /{tipo}/{cnpj}` corpo `{"<tipo>": {"itens": [...]}}` → resposta com `inseridos`/`inseridas` e `atualizados`/`atualizadas` (a grafia varia por tipo; aceitar as duas).
- Timeout de 120 s por requisição.

Regra de sucesso de um lote: status 200 ou 201, corpo JSON e presença de pelo menos uma das chaves de contagem acima. Qualquer outra coisa é falha.
Novas tentativas por lote: até 3 tentativas no total, chamando `espera(5)` e depois `espera(30)`. Status 401 dispara `autenticar()` uma única vez por lote e repete sem gastar tentativa. Esgotadas as tentativas, levanta `ErroWebJasper` com tipo, número do lote, status e os primeiros 300 caracteres do corpo — nunca o token ou a senha.

- [ ] **Step 1: Escrever os testes que falham** (com `httpx.MockTransport` e `espera=lambda s: None`)

```python
def test_fatiar():
    assert [len(l) for l in fatiar(list(range(6001)))] == [3000, 3000, 1]
    assert list(fatiar([])) == []

def test_autenticar_e_listar_lojas():   # handler devolve token "T" e duas lojas
    assert cliente.listar_lojas() == {"1": "LOJA 01", "2": "LOJA 02"}
    assert pedidos[1].headers["authorization"] == "Bearer T"
    assert json.loads(pedidos[0].content) == {"usuario": "x", "senha": "y"}

def test_enviar_fatiado_soma_contagens():   # 6001 itens; cada resposta {"inseridas": n, "atualizadas": 0}
    r = cliente.enviar("vendas", itens)
    assert (r.registros, r.lotes, r.inseridos, r.atualizados) == (6001, 3, 6001, 0)
    assert list(json.loads(posts[0].content)) == ["vendas"]
    assert len(json.loads(posts[0].content)["vendas"]["itens"]) == 3000

def test_enviar_lista_vazia_nao_faz_post():
    assert cliente.enviar("vendas", []) == ResultadoEnvio(0, 0, 0, 0) and posts == []

def test_falha_passageira_e_repetida():     # 500, depois 201
    assert cliente.enviar("produtos", [{}]).lotes == 1 and len(posts) == 2

def test_200_com_corpo_de_erro_e_falha():   # sempre 200 {"retornos": {"mensagem": "erro"}}
    with pytest.raises(ErroWebJasper):
        cliente.enviar("produtos", [{}])
    assert len(posts) == 3

def test_corpo_nao_json_e_falha():          # 200 "<html>"
    with pytest.raises(ErroWebJasper):
        cliente.enviar("produtos", [{}])

def test_401_reautentica_uma_vez():         # 401, nova auth, 201
    cliente.enviar("produtos", [{}])
    assert caminhos == ["/auth/C", "/produtos/C", "/auth/C", "/produtos/C"]

def test_erro_nao_vaza_segredo():
    with pytest.raises(ErroWebJasper) as e:
        cliente.enviar("produtos", [{}])
    assert "y" not in str(e.value).split() and "T" not in str(e.value).split()
```

- [ ] **Step 2: Rodar e ver falhar** — `python -m pytest tests/test_webjasper.py -q`.
- [ ] **Step 3: Implementar `app/webjasper.py`** com `httpx.Client(base_url="https://api.webjasper.com.br", transport=transport, timeout=120)`.
- [ ] **Step 4: Rodar e ver passar.**

---

### Task 3: Leitura do Winthor

**Files:**
- Create: `app/winthor.py`, `app/sql/fornecedores.sql`, `app/sql/produtos.sql`, `app/sql/vendas.sql`

**Interfaces:**
- Consumes: `config.Config`
- Produces:
  - `winthor.conectar(cfg: Config) -> oracledb.Connection` (gerenciador de contexto)
  - `winthor.buscar_fornecedores(conn) -> list[dict]`
  - `winthor.buscar_produtos(conn, filial: str, dia: date) -> list[dict]`
  - `winthor.buscar_vendas(conn, filial: str, dia: date) -> list[dict]`
  - Cada dict usa o nome da coluna em minúsculas. Parâmetros sempre por bind (`:filial`, `:dia`), nunca concatenados.

Sem teste unitário: o que importa aqui é o SQL contra o banco real, verificado no Step 2.

`fornecedores.sql`
```sql
SELECT f.codfornec, f.fornecedor, f.cgc
  FROM pcfornec f
```

`produtos.sql`
```sql
WITH emb AS (
  SELECT e.codprod, e.codauxiliar, e.pvenda, e.pvendaatac, e.dtinativo,
         ROW_NUMBER() OVER (
           PARTITION BY e.codprod
           ORDER BY CASE WHEN e.codauxiliar = p.codauxiliar THEN 0 ELSE 1 END,
                    CASE WHEN e.dtinativo IS NULL THEN 0 ELSE 1 END,
                    e.codauxiliar) rn
    FROM pcembalagem e
    JOIN pcprodut p ON p.codprod = e.codprod
   WHERE e.codfilial = :filial
     AND NVL(e.qtunit, 1) = 1
     AND NVL(e.codauxiliar, 0) > 0
)
SELECT p.codprod, emb.codauxiliar AS ean, p.descricao,
       p.alturam3, p.larguram3, p.comprimentom3, p.pesoliq,
       d.descricao AS secao, c.descricao AS subsecao,
       g.categoria, sg.subcategoria,
       s.custofin, emb.pvenda, emb.pvendaatac, s.qtestger,
       p.dtcadastro, f.cgc, p.dtexclusao, emb.dtinativo, p.prazoval
  FROM pcprodut p
  JOIN pcest s ON s.codprod = p.codprod AND s.codfilial = :filial
  LEFT JOIN emb ON emb.codprod = p.codprod AND emb.rn = 1
  LEFT JOIN pcdepto d ON d.codepto = p.codepto
  LEFT JOIN pcsecao c ON c.codsec = p.codsec
  LEFT JOIN pccategoria g ON g.codsec = p.codsec AND g.codcategoria = p.codcategoria
  LEFT JOIN pcsubcategoria sg ON sg.codsec = p.codsec
       AND sg.codcategoria = p.codcategoria AND sg.codsubcategoria = p.codsubcategoria
  LEFT JOIN pcfornec f ON f.codfornec = p.codfornec
 WHERE (p.dtexclusao IS NULL AND (s.qtestger > 0 OR s.dtultsaida >= :dia - 90))
    OR p.dtexclusao >= :dia - 90
    OR emb.dtinativo >= :dia - 90
```

`vendas.sql`
```sql
SELECT m.codprod,
       SUM(m.qt) AS qt,
       SUM(m.qt * m.punit) AS venda,
       SUM(m.qt * NVL(m.custofin, 0)) AS custo_total,
       MAX((SELECT MAX(e.pvendaatac) FROM pcembalagem e
             WHERE e.codprod = m.codprod AND e.codfilial = m.codfilial
               AND NVL(e.qtunit, 1) = 1)) AS pvendaatac
  FROM pcmov m
 WHERE m.codfilial = :filial
   AND m.dtmov >= :dia
   AND m.dtmov <  :dia + 1
   AND m.codoper = 'S'
   AND m.dtcancel IS NULL
 GROUP BY m.codprod
```

- [ ] **Step 1: Implementar `app/winthor.py`**: lê cada `.sql` de `app/sql/`, executa com `cursor.arraysize = 5000` e devolve lista de dicts.

- [ ] **Step 2: Verificar contra o banco real (somente leitura)**

Script de uso único fora do projeto, carregando o `.env` de `visao-a-vista` e `ORACLE_CLIENT_DIR=C:\instantclient_23_0`, para a filial `1` e D-1. Esperado:
- fornecedores: perto de 6.800 linhas;
- produtos: entre 12.000 e 22.000 linhas, `codprod` sem repetição;
- vendas: entre 3.000 e 5.000 linhas, `codprod` sem repetição, e a soma de `venda` igual à de `SELECT SUM(qt*punit) FROM pcmov` com os mesmos filtros;
- cada consulta em menos de 60 s.

Se `produtos.sql` passar de 60 s, registrar o tempo e avisar antes de seguir.

---

### Task 4: Estado dos dias enviados

**Files:**
- Create: `app/estado.py`
- Test: `tests/test_estado.py`

**Interfaces:**
- Produces:
  - `class Estado(caminho: Path)`
    - `.ultimo(tipo: str) -> date | None`
    - `.registrar(tipo: str, dia: date) -> None` — só avança, nunca retrocede; grava em arquivo temporário e renomeia.
  - `dias_pendentes(ultimo: date | None, ontem: date, limite: int = 7) -> list[date]` — do mais antigo ao mais novo.

- [ ] **Step 1: Escrever os testes que falham**

```python
ONTEM = date(2026, 12, 1)

def test_sem_historico_envia_so_ontem():
    assert dias_pendentes(None, ONTEM) == [ONTEM]

def test_em_dia_nao_ha_pendencia():
    assert dias_pendentes(ONTEM, ONTEM) == []

def test_recupera_dias_perdidos_em_ordem():
    assert dias_pendentes(date(2026, 11, 28), ONTEM) == [date(2026, 11, 29), date(2026, 11, 30), ONTEM]

def test_limite_de_sete_dias():
    p = dias_pendentes(date(2026, 10, 1), ONTEM)
    assert len(p) == 7 and p[0] == date(2026, 11, 25) and p[-1] == ONTEM

def test_registrar_persiste_e_nao_retrocede(tmp_path):
    e = Estado(tmp_path / "estado.json")
    assert e.ultimo("vendas") is None
    e.registrar("vendas", ONTEM)
    e.registrar("vendas", date(2026, 11, 20))
    assert Estado(tmp_path / "estado.json").ultimo("vendas") == ONTEM

def test_arquivo_corrompido_equivale_a_vazio(tmp_path):
    (tmp_path / "estado.json").write_text("{quebrado")
    assert Estado(tmp_path / "estado.json").ultimo("vendas") is None
```

- [ ] **Step 2: Rodar e ver falhar.** — `python -m pytest tests/test_estado.py -q`
- [ ] **Step 3: Implementar `app/estado.py`.**
- [ ] **Step 4: Rodar e ver passar.**

---

### Task 5: Ciclo de envio e linha de comando

**Files:**
- Create: `app/ciclo.py`, `app/cli.py`
- Test: `tests/test_ciclo.py`

**Interfaces:**
- Consumes: tudo das Tarefas 1 a 4.
- Produces:
  - `@dataclass class ResultadoDia: dia: date; ok: dict[str, bool]; avisos: list[str]` com `.sucesso -> bool` (todos os tipos pedidos ok).
  - `ciclo.enviar_dia(dia: date, cfg: Config, cliente, banco, estado: Estado, tipos: Sequence[str] = TIPOS, simular: bool | None = None) -> ResultadoDia`
    - `banco` é qualquer objeto com `buscar_fornecedores()`, `buscar_produtos(filial, dia)`, `buscar_vendas(filial, dia)` — nos testes, um dublê.
  - `ciclo.enviar_pendentes(hoje: date, cfg, cliente, banco, estado) -> list[ResultadoDia]`
  - `python -m app.cli [--data AAAA-MM-DD] [--so TIPO] [--simular]` — sem `--data`, envia os pendentes; código de saída 1 se algo falhou.

Comportamento de `enviar_dia`:
1. `cliente.autenticar()` e `cliente.listar_lojas()`. Lojas de `cfg.lojas` ausentes na WebJasper geram aviso e são puladas; se nenhuma sobrar, todos os tipos ficam com falha.
2. Fornecedores: uma vez, sem loja. Produtos e vendas: por loja.
3. Registros `None` das funções `montar_*` são descartados e contados no log.
4. Em simulação: grava `saida/<dia>/<tipo>[-<filial>].json` com o corpo exato que seria enviado, não chama `cliente.enviar` e não chama `estado.registrar`.
5. Envio real: um tipo só é marcado ok, e registrado no estado, se todas as suas lojas foram enviadas sem `ErroWebJasper`. A falha de um tipo ou loja não interrompe os demais.
6. Uma linha de log por tipo e loja: lidos, descartados, lotes, inseridos, atualizados.

`enviar_pendentes` calcula, por tipo, `dias_pendentes(estado.ultimo(tipo), hoje - 1 dia)` e chama `enviar_dia` uma vez por dia com os tipos pendentes daquele dia. Fornecedores não têm data: basta o último dia.

- [ ] **Step 1: Escrever os testes que falham** (dublês de `cliente` e `banco` que registram chamadas)

```python
def test_envio_real_registra_estado(cfg_real, tmp_path):
    r = enviar_dia(DIA, cfg_real, cliente, banco, estado)
    assert r.sucesso
    assert [c[0] for c in cliente.envios] == ["fornecedores", "produtos", "produtos", "vendas", "vendas"]
    assert estado.ultimo("vendas") == DIA

def test_simulacao_grava_arquivos_e_nao_envia(cfg, tmp_path):
    r = enviar_dia(DIA, cfg, cliente, banco, estado)          # cfg.simular é True
    assert cliente.envios == [] and estado.ultimo("vendas") is None
    corpo = json.loads((cfg.dir_saida / "2026-12-01" / "vendas-1.json").read_text("utf-8"))
    assert corpo["vendas"]["itens"][0]["usuario_webjasper"] == "LOJA 01"

def test_loja_ausente_na_webjasper_e_pulada(cfg_real):       # LOJAS=1,2 mas /lojas só tem "1"
    r = enviar_dia(DIA, cfg_real, cliente, banco, estado)
    assert r.sucesso and any("2" in a for a in r.avisos)
    assert [c[0] for c in cliente.envios].count("vendas") == 1

def test_dia_sem_vendas_conta_como_enviado(cfg_real):        # banco devolve [] para vendas
    r = enviar_dia(DIA, cfg_real, cliente, banco, estado, tipos=("vendas",))
    assert r.ok == {"vendas": True} and estado.ultimo("vendas") == DIA

def test_falha_em_um_tipo_nao_impede_os_outros(cfg_real):    # cliente.enviar levanta ErroWebJasper em "produtos"
    r = enviar_dia(DIA, cfg_real, cliente, banco, estado)
    assert r.ok == {"fornecedores": True, "produtos": False, "vendas": True}
    assert estado.ultimo("produtos") is None and estado.ultimo("vendas") == DIA

def test_registros_descartados_nao_sao_enviados(cfg_real):   # um produto sem EAN entre três
    enviar_dia(DIA, cfg_real, cliente, banco, estado, tipos=("produtos",))
    assert all(len(itens) == 2 for tipo, itens in cliente.envios)

def test_pendentes_recupera_dias(cfg_real):                  # estado: vendas em 28/11; hoje 02/12
    rs = enviar_pendentes(date(2026, 12, 2), cfg_real, cliente, banco, estado)
    assert [r.dia for r in rs if "vendas" in r.ok] == [date(2026, 11, 29), date(2026, 11, 30), date(2026, 12, 1)]
```

- [ ] **Step 2: Rodar e ver falhar.** — `python -m pytest tests/test_ciclo.py -q`
- [ ] **Step 3: Implementar `app/ciclo.py` e `app/cli.py`.** O `cli` monta `Config`, `ClienteWebJasper`, um adaptador de `winthor` com a conexão aberta e `Estado(cfg.dir_dados / "estado.json")`. `--simular` força simulação mesmo com `SIMULAR=false`; não existe opção de linha de comando para forçar envio real.
- [ ] **Step 4: Rodar a suíte inteira** — `python -m pytest -q` → tudo passa.

---

### Task 6: Serviço agendado, Docker e README

**Files:**
- Create: `app/servico.py`, `Dockerfile`, `docker-compose.yml`, `README.md`
- Test: `tests/test_servico.py`

**Interfaces:**
- Consumes: `ciclo.enviar_pendentes`, `config.carregar`.
- Produces:
  - `servico.proxima_execucao(agora: datetime, horario: time) -> datetime` — `agora` com fuso `America/Rio_Branco`.
  - `python -m app.servico` — ao iniciar, roda `enviar_pendentes` uma vez; depois dorme até a próxima execução, para sempre. Exceção num ciclo é registrada e o laço continua.
  - `GET /health` na porta 8080: 200 `{"ok": true}` se o último ciclo terminou sem falha (ou ainda não houve ciclo), 503 caso contrário. O corpo traz `ultimo_ciclo` e `simulando`.

- [ ] **Step 1: Escrever os testes que falham**

```python
TZ = ZoneInfo("America/Rio_Branco")

def test_antes_do_horario_roda_hoje():
    assert proxima_execucao(datetime(2026, 12, 2, 3, 0, tzinfo=TZ), time(5, 0)) == datetime(2026, 12, 2, 5, 0, tzinfo=TZ)

def test_depois_do_horario_roda_amanha():
    assert proxima_execucao(datetime(2026, 12, 2, 5, 0, tzinfo=TZ), time(5, 0)) == datetime(2026, 12, 3, 5, 0, tzinfo=TZ)
```

- [ ] **Step 2: Rodar e ver falhar; implementar `app/servico.py`; rodar e ver passar.**

- [ ] **Step 3: Escrever `Dockerfile` e `docker-compose.yml`**

Copiar de `../visao-a-vista/Dockerfile` o trecho que instala o Oracle Instant Client e define `ORACLE_CLIENT_DIR`. Comando: `python -m app.servico`. No compose: `env_file: .env`, `TZ=America/Rio_Branco`, `restart: unless-stopped`, porta `8081:8080`, volumes `./dados:/app/dados` e `./saida:/app/saida`, `healthcheck` em `/health`.

- [ ] **Step 4: Escrever `README.md`** (em português): para que serve, como subir, variáveis do `.env`, os três comandos manuais (`docker compose exec envio python -m app.cli …`), como ler o log, como passar de simulação para envio real, e o aviso de que o banco é acessado somente para leitura.

- [ ] **Step 5: Verificar a imagem** — `docker compose build` termina sem erro. Se o Docker Desktop estiver desligado, registrar que a imagem não foi verificada.

---

### Task 7: Validação com dados reais, em simulação

**Files:** nenhum arquivo novo no projeto.

- [ ] **Step 1:** Com o `.env` do projeto preenchido pelo Carlos (Oracle e WebJasper) e `SIMULAR=true`, rodar `python -m app.cli --data <ontem> --simular`.
- [ ] **Step 2:** Conferir em `saida/<ontem>/`: um arquivo de fornecedores e um de produtos e de vendas por loja; campos iguais aos exemplos da documentação; soma de `venda_rs` por loja igual à do `PCMOV`; contagem de registros coerente com a Tarefa 3.
- [ ] **Step 3:** Entregar ao Carlos um resumo com contagens por loja, três registros de exemplo de cada tipo e as lojas que a WebJasper devolveu em `/lojas`. O envio real só é ligado por ele.

Se as credenciais da WebJasper ainda não existirem, rodar os Steps 1 e 2 com um cliente dublê que devolve as lojas de `LOJAS` com nomes `LOJA <n>` e dizer claramente que a autenticação e o casamento de lojas não foram testados.
