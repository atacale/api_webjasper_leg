# Envio diário Winthor → WebJasper — desenho

Data: 02/12/2026 · Situação: aprovado em 02/12/2026 (lojas 1, 2, 5, 6 e 8; sem validades na primeira versão)

## Para que serve

A WebJasper (gestão de gôndola/planograma) precisa receber todo dia os dados
do dia anterior: produtos, vendas, fornecedores e validades. Hoje não há nada
automatizado. Este serviço lê o Winthor (Oracle, somente leitura) e envia
para a API deles sozinho, toda madrugada.

Documentação da API: https://api.webjasper.com.br/documentacao.php (v1.0.17).

## Objetivos

- Enviar todo dia, sem intervenção, os dados de D-1 das lojas atendidas.
- Poder reenviar um dia específico com um comando quando algo falhar.
- Deixar registrado o que foi enviado e o que a WebJasper respondeu
  (coletados, inseridos, atualizados).
- Poder simular um envio sem transmitir nada, para conferir os dados antes.

## Fora do escopo

- Expor uma API nossa para terceiros consultarem.
- Usar a parametrização de gôndola que a WebJasper devolve (GET). O serviço só
  consulta `/lojas` para casar os nomes das lojas.
- Tela ou painel. O acompanhamento é por log.

## O que faria isso ser um fracasso

- Gravar qualquer coisa no Winthor. O usuário de banco é somente leitura e
  todas as consultas são SELECT.
- Pesar no Oracle em horário de loja aberta.
- Falhar em silêncio: um dia sem envio precisa aparecer no log como erro.
- Duplicar vendas ao reenviar um dia.

## Restrições

- Oracle 11.2.0.4: exige o driver `oracledb` em modo thick com Instant Client
  (mesma solução do `visao-a-vista`).
- API: token válido por 24 h; no máximo 3.000 registros por requisição; os
  campos ID são chave primária (reenviar atualiza em vez de duplicar).
- Não há ambiente de teste documentado. O primeiro envio real só acontece
  depois de um envio simulado conferido e do seu aval.

## Abordagens consideradas

1. **Serviço Docker próprio, sempre ligado, com agendamento interno — escolhida.**
   Sobe como o painel (`docker compose up -d`), sem configurar nada no
   servidor. Custo: um contêiner a mais.
2. Programa que roda e encerra, disparado pelo Agendador de Tarefas/cron.
   Mais simples por dentro, mas o agendamento fica fora do projeto.
3. Embutir no `visao-a-vista`. Descartada: uma falha no envio poderia
   derrubar o painel da TV.

Escolha feita por você em 02/12/2026.

## Como funciona

Projeto novo `webjasper-envio/`, ao lado do `visao-a-vista`, em Python.

**Ciclo diário (05:00, horário de Rio Branco — decisão minha):**

1. Autentica em `POST /auth/{cnpj}` e guarda o token em memória.
2. Lê `GET /lojas/{cnpj}`. Cada loja vem com `cod_interno` e `loja` (nome).
   O `cod_interno` é casado com o código da filial no Winthor; o nome vira o
   campo `usuario_webjasper` de cada registro. Só são enviadas as lojas que
   existem dos dois lados e estão na lista `LOJAS` do `.env`.
3. Envia, nesta ordem: fornecedores, produtos, vendas, (validades — ver
   pendências). Cada tipo é fatiado em lotes de até 3.000.
4. Registra no log, por tipo e loja: registros lidos, lotes enviados e os
   totais devolvidos pela API.

Fornecedores vão uma vez por empresa (o registro não tem loja). Produtos,
vendas e validades vão por loja. Segundo a documentação, a chave de produto
na WebJasper é EAN + loja, então o mesmo `id_produto` em lojas diferentes
não se sobrescreve.

**Dias perdidos (decisão minha):** o serviço grava, num arquivo em volume do
Docker, o último dia enviado com sucesso de cada tipo. Ao iniciar e a cada
ciclo, envia os dias que faltam, do mais antigo ao mais novo, até 7 dias
para trás. Assim, um servidor desligado às 05:00 se recupera sozinho; além
de 7 dias, só com o comando manual.

**Simulação (decisão minha):** simular significa não enviar dados. A
autenticação e a leitura de `/lojas` acontecem normalmente, para que os
arquivos simulados já saiam com o nome certo de cada loja. Envios simulados
não contam como dia enviado.

**Falhas:** cada lote é tentado até 3 vezes com espera crescente. Se o token
for recusado, autentica de novo uma vez. Um tipo que falha não impede os
outros. Se algo ficou sem enviar, o ciclo termina com erro no log e o
`/health` do contêiner passa a acusar. Como os IDs são chave primária,
reenviar o dia inteiro é seguro.

**Comandos manuais** (dentro do contêiner):

- `enviar --data 2026-12-01` reenvia um dia.
- `enviar --data 2026-12-01 --simular` gera os arquivos JSON em `saida/` sem
  transmitir nada.
- `enviar --so vendas` limita a um tipo.

## De onde sai cada dado (Winthor)

Verificado no banco em 02/12/2026.

**Fornecedores** — `PCFORNEC` (6,8 mil registros, 3 lotes):
`id` = CODFORNEC · `fornecedor` = FORNECEDOR · `cnpj_cpf_fornecedor` = CGC só dígitos.

**Produtos** — um registro por produto e loja:

| Campo da API | Origem |
|---|---|
| id_produto | PCPRODUT.CODPROD |
| ean | PCEMBALAGEM.CODAUXILIAR da embalagem unitária (QTUNIT = 1) da filial |
| descricao | PCPRODUT.DESCRICAO |
| altura, largura, comprimento | PCPRODUT.ALTURAM3, LARGURAM3, COMPRIMENTOM3 (cm); 0 quando vazio |
| peso | PCPRODUT.PESOLIQ |
| secao | PCDEPTO.DESCRICAO |
| subsecao | PCSECAO.DESCRICAO |
| categoria e grupo | PCCATEGORIA.CATEGORIA |
| subgrupo | PCSUBCATEGORIA.SUBCATEGORIA |
| custo | PCEST.CUSTOFIN da filial |
| preco_venda | PCEMBALAGEM.PVENDA |
| preco_venda_atacado | PCEMBALAGEM.PVENDAATAC (0 quando não há) |
| margem | (preco_venda − custo) ÷ preco_venda × 100 |
| estoque | PCEST.QTESTGER da filial |
| data_registro_produto | PCPRODUT.DTCADASTRO |
| cnpj_cpf_fornecedores | PCFORNEC.CGC do PCPRODUT.CODFORNEC |
| usuario_webjasper | nome da loja vindo de `/lojas` |
| ativo | 1 se o produto não está excluído e a embalagem não está inativa |
| controla_validade | 1 se PCPRODUT.PRAZOVAL > 0 |

Embalagem unitária (decisão minha): quando a loja tem mais de uma embalagem
com QTUNIT = 1, vale a ativa; entre as ativas, a que tem o mesmo EAN do
cadastro do produto (PCPRODUT.CODAUXILIAR); se nenhuma bater, a de menor EAN. Produto sem
embalagem unitária ou sem EAN na loja não é enviado, e a quantidade
descartada aparece no log.

Quais produtos vão (decisão minha): os não excluídos que, na loja, têm
estoque ou tiveram saída nos últimos 90 dias. Além deles, vão com
`ativo` = 0 os produtos excluídos ou com embalagem inativada nos últimos 90
dias, para que a desativação chegue à WebJasper. Produto apenas sem giro
continua ativo lá. O cadastro tem 111 mil
produtos, mas só 24 mil não excluídos; com esse filtro são cerca de 15 a 18
mil por loja, perto de 30 lotes por dia no total. Mandar o cadastro inteiro
seriam mais de 180 lotes diários, quase todos de itens mortos.

**Vendas** — `PCMOV` com CODOPER = 'S', não canceladas, de D-1, somadas por
loja e produto (cerca de 17 mil registros por dia, 6 lotes):

| Campo da API | Origem |
|---|---|
| id | número montado: data AAMMDD + filial com 2 dígitos + produto com 7 dígitos |
| id_produto | CODPROD |
| qtd_vendida | soma de QT |
| venda_rs | soma de QT × PUNIT |
| custo | custo médio unitário: soma de QT × CUSTOFIN ÷ soma de QT |
| preco_venda | venda_rs ÷ qtd_vendida |
| preco_venda_atacado | PCEMBALAGEM.PVENDAATAC atual |
| margem | (venda_rs − custo total) ÷ venda_rs × 100 |
| usuario_webjasper | nome da loja |
| data_registro_venda | D-1 |

O `id` montado é sempre o mesmo para a mesma loja, produto e dia, e é isso
que impede duplicidade no reenvio. Devoluções não são descontadas.

**Validades** — ver pendências. O Winthor de vocês não guarda validade do
estoque (`PCLOTE` e `PCESTENDERECO` vazias, sem WMS). A única validade
registrada é a conferida no recebimento (`PCBONUSI.DTVALIDADE`, preenchida
em 95% dos itens).

## Configuração (`.env`, fora do Git)

`ORACLE_USER`, `ORACLE_PASSWORD`, `ORACLE_DSN` · `WEBJASPER_CNPJ`,
`WEBJASPER_USUARIO`, `WEBJASPER_SENHA` · `LOJAS=1,2,5,6,8` ·
`HORARIO_ENVIO=05:00` · `SIMULAR=true` (padrão; o envio real exige mudar
para `false`).

## Pendências que dependem de você ou da WebJasper

1. Quais lojas enviar. Proposta: 1, 2, 5, 6 e 8 (as que têm venda de
   varejo). A filial 10 (Atacale Distribuidora) também vende, em volume
   pequeno.
2. Validades: enviar a validade conferida no recebimento, ou deixar esse
   envio de fora na primeira versão.
3. Com a WebJasper: se o `id` de venda é único por empresa (assumido) e
   qual nível da nossa árvore mercadológica deve ir em `categoria`, que é o
   campo que eles usam no planograma.

## O que fica a cargo de quem construir

Estrutura interna dos módulos, biblioteca HTTP, formato exato do log e dos
arquivos de simulação, e os testes (regras de montagem de registros,
fatiamento em lotes e novas tentativas, com a API simulada).
