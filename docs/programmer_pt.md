# Execução do programa e lógica principal

O programa principal, conforme implementado atualmente, comporta-se da seguinte forma:

![Grafo de fluxo de controlo do Namespace Remover](figs/ctrl_flow_diagram.png)

*Figura 27 do Manual do Programador entregue (D2.A). Os passos acrescentados
depois estão em [Adições posteriores ao manual entregue](#adições-posteriores-ao-manual-entregue).*

Quando executado como script, o programa começa por configurar o registo de
logs, analisar a linha de comandos (`parse_args()`) e validar a configuração
(`settings.check()`). Depois, `main()` orquestra a execução nos seguintes
passos:

1. **Autenticação.** `Auth.login()` realiza a autenticação OIDC usando uma
   password grant para obter um token de acesso e um token de atualização a
   partir da instância Keycloak da infraestrutura. Se falhar, a execução termina
   com estado de saída 1.
2. **Sessão.** `open_session()` cria um `aiohttp.ClientSession` partilhado,
   apontado para o endpoint da API v2 do Ditto com o token de acesso definido
   como cabeçalho `Authorization` do tipo bearer.
3. **Pesquisa.** `find_things()` recupera Things do endpoint `search/things` do
   Eclipse Ditto, opcionalmente filtrados por namespace e/ou por uma consulta
   RQL personalizada. Cada resposta contém uma lista de valores `thingId` e, se
   existirem mais resultados, uma string de cursor para paginação. **Todas as
   páginas** são obtidas e os identificadores são acumulados em memória; nesta
   fase não se elimina nada. Se a pesquisa falhar, a execução termina com estado
   de saída 1 e nada foi eliminado. Se não for encontrado nenhum Thing, a
   execução termina com estado de saída 0.
4. **Confirmação.** `confirm_deletion()` mostra um resumo (número de Things,
   filtros e até 10 identificadores) e pede confirmação (`[y/N]`). Com
   `-y`/`--yes` a pergunta é ignorada. Se a confirmação for recusada (ou se a
   entrada não for um terminal interativo e não tiver sido indicado `-y`), a
   execução termina com estado de saída 1 e nada é eliminado. Ctrl+C no pedido
   conta como recusa (ver [Interface de Confirmação](#interface-de-confirmação)).
5. **Eliminação.** `delete_all()` emite um pedido DELETE para cada `thingId`
   contra a API Ditto, em lotes de `BATCH_SIZE` (50) Things. Antes de cada lote,
   o token é verificado e, se necessário, renovado.
6. **Limpeza.** Em todos os casos, depois de a sessão ter sido aberta, um bloco
   `finally` fecha a sessão HTTP e termina a sessão OIDC (logout).

O token de acesso é verificado antes de cada página de pesquisa e antes de cada
lote de eliminações: quando faltam menos de `Auth.MARGIN` (30 segundos) para
expirar, é realizada de forma transparente uma atualização de token e o novo
token é definido na sessão partilhada.

O diagrama de sequência do fluxo de execução principal é o seguinte:

![Diagrama de sequência do Namespace Remover](figs/seq_diagram.png)

*Figura 28 do Manual do Programador entregue (D2.A). Os passos acrescentados
depois estão em [Adições posteriores ao manual entregue](#adições-posteriores-ao-manual-entregue).*

O programa executa uma única execução e termina. Destina-se a ser executado
periodicamente, como tarefa cron do sistema ou Kubernetes CronJob, podendo
também ser executado manualmente. Num script ou numa execução agendada não
existe terminal interativo, pelo que é necessário indicar `-y`/`--yes`; caso
contrário, nada é eliminado (estado de saída 1). O repositório não tem
artefactos de implantação (sem Dockerfile, chart Helm nem manifesto de
CronJob).

O estado de saída do programa é:

| Estado | Significado |
| ------ | ----------- |
| `0` | A execução terminou e nenhum `DELETE` falhou (inclui "No things found"). |
| `1` | Configuração em falta; autenticação falhada; renovação do token falhada (antes de uma página de pesquisa, caso em que nada foi eliminado, ou antes de um lote de eliminações, caso em que os restantes Things não foram eliminados); pesquisa falhada; eliminação não confirmada; entrada não interativa sem `-y`/`--yes`; ou pelo menos um `DELETE` falhou. |
| `2` | Erro de utilização (sem `--namespaces` nem `--query`, ou argumento inválido). Nada é eliminado. |
| `130` | Interrompido com Ctrl+C durante a pesquisa ou a eliminação (fora do pedido de confirmação): `ERROR: Interrupted by the user`, sem traceback. |

---

# Estrutura do Código

O programa está logicamente estruturado da seguinte forma:

![Grafo de dependências e estrutura do código do Namespace Remover](figs/dependency_diagram.png)

*Figura 29 do Manual do Programador entregue (D2.A). Os passos acrescentados
depois estão em [Adições posteriores ao manual entregue](#adições-posteriores-ao-manual-entregue).*

> **_NOTA_**: Para facilitar a compreensão deste diagrama: É utilizada uma notação
> `ball and socket`, onde uma bola representa o fornecimento de uma interface e uma tomada
> representa o consumo dessa interface. É utilizada para mostrar as dependências
> entre componentes internos do sistema (e a interação com sistemas
> externos).

O ponto de entrada do programa é `main.py`. A sua função `main()` limita-se a
orquestrar o ciclo de vida, chamando os restantes módulos:

- `args.py` — Parser da linha de comandos, dataclass `Arguments` e `parse_args()`
- `settings.py` — Configuração (instância partilhada `settings`, `SettingsError`)
- `oidc.py` — Autenticação com Keycloak (classe `Auth`)
- `ditto.py` — Sessão HTTP autenticada para a API do Eclipse Ditto
- `search.py` — Pesquisa de Things no Eclipse Ditto
- `confirm.py` — Resumo e pedido de confirmação antes de eliminar
- `delete.py` — Eliminação de Things no Eclipse Ditto

As dependências entre módulos são as seguintes: `main.py` importa todos os
outros; `search.py` e `delete.py` importam `Auth` de `oidc.py`; `ditto.py`
importa `Auth` de `oidc.py` e `settings` de `settings.py`; `oidc.py` importa
`settings` de `settings.py`; `args.py` e `confirm.py` só dependem da biblioteca
padrão.

Ao contrário de um projeto maior, não existe um diretório `models/` ou `utils/` separado.
Os modelos de dados são definidos diretamente no módulo que os utiliza
(ex.: `Tokens` em `oidc.py`, `SearchResponse` em `search.py`).

---

# Modelos de Dados

Os modelos de dados neste projeto são criados usando o `BaseModel` do
`pydantic`. Por uma questão de organização, cada modelo é definido no módulo
que é dono da sua lógica, em vez de num diretório `models/` separado.

Os seguintes modelos estão definidos:

- **`Tokens`** (definido em `oidc.py`) — Representa o par de tokens OIDC devolvido
  pelo Keycloak. Campos:
  - `access: str` — O token de acesso (JWT) usado em pedidos à API.
  - `refresh: str` — O token de atualização usado para obter um novo token de acesso quando
    o atual expirar.
  - `expiry: datetime` — Um `datetime` UTC calculado que indica quando o token de acesso
    expira, derivado da declaração `expires_in` devolvida pelo Keycloak.

- **`SearchResponse`** (definido em `search.py`) — Representa uma resposta
  paginada do endpoint `search/things` do Ditto. Campos:
  - `things: list[str]` — Uma lista de strings `thingId` devolvidas pela pesquisa.
  - `cursor: str | None` — Uma string de cursor opcional para obter a página seguinte
    de resultados. Quando `None`, todos os resultados foram consumidos.

- **`OidcSettings`** (definido em `settings.py`) — Agrupa as definições OIDC
  (ver [Configuração](#configuração)).

A única outra estrutura é a dataclass `Arguments` (definida em `args.py`),
descrita em [Argumentos de CLI](#argumentos-de-cli).

---

# Configuração

A configuração é tratada através de `settings.py`, que utiliza
`pydantic-settings` para carregar definições de um ficheiro `config.toml` e/ou
de variáveis de ambiente. A classe `Settings` é uma subclasse de `BaseSettings`;
a classe aninhada `OidcSettings` é um simples `BaseModel`:

```python
class SettingsError(Exception):
    """Raised when mandatory settings are missing."""


# The configuration file lives in the project root (next to main.py),
# regardless of the directory the program is launched from.
CONFIG_FILE = Path(__file__).resolve().parent / "config.toml"


class OidcSettings(BaseModel):
    realm: str = ""
    username: str = ""
    password: str = ""
    client_id: str = ""
    scope: str = "openid"


class Settings(BaseSettings):
    """Settings loaded from environment variables and from config.toml."""

    model_config = SettingsConfigDict(
        toml_file=CONFIG_FILE,
        env_nested_delimiter="__",
        nested_model_default_partial_update=True,
    )

    base_url: str = ""
    oidc: OidcSettings = Field(default_factory=OidcSettings)
```

É criado um singleton ao nível do módulo no momento da importação:

```python
settings = Settings()
```

Este singleton é importado em todo o código como
`from settings import settings`. Todos os componentes acedem à configuração através
desta única instância, evitando a necessidade de passar objetos de configuração através
de parâmetros de funções.

Como `OidcSettings` é um `BaseModel` e não um `BaseSettings`, as variáveis OIDC
só são lidas através dos nomes aninhados `OIDC__*` abaixo; variáveis soltas do
ambiente, como `USERNAME` ou `PASSWORD`, não são lidas. As definições podem ser
fornecidas através de variáveis de ambiente usando um separador de dois
underscores (`__`) para campos aninhados:

| Variável de ambiente | Campo correspondente |
| ------------------- | ------------------- |
| `BASE_URL` | `base_url` |
| `OIDC__REALM` | `oidc.realm` |
| `OIDC__USERNAME` | `oidc.username` |
| `OIDC__PASSWORD` | `oidc.password` |
| `OIDC__CLIENT_ID` | `oidc.client_id` |
| `OIDC__SCOPE` | `oidc.scope` |

O método de classe `settings_customise_sources` é substituído para usar variáveis
de ambiente e uma fonte de ficheiro TOML (por esta ordem), permitindo que as variáveis
de ambiente substituam valores em `config.toml`:

```python
@classmethod
def settings_customise_sources(
    cls,
    settings_cls: type[BaseSettings],
    init_settings: PydanticBaseSettingsSource,
    env_settings: PydanticBaseSettingsSource,
    dotenv_settings: PydanticBaseSettingsSource,
    file_secret_settings: PydanticBaseSettingsSource,
) -> tuple[PydanticBaseSettingsSource, ...]:
    return (
        env_settings,
        TomlConfigSettingsSource(settings_cls),
    )
```

O ficheiro `config.toml` é resolvido através de `CONFIG_FILE`: deve ser colocado
no diretório raiz do projeto (o diretório onde `main.py` se encontra) e é
encontrado independentemente do diretório a partir do qual o programa é lançado.
Um modelo é disponibilizado em `config.toml.example`.

Todos os campos têm como valor predefinido uma string vazia, para que o
singleton `settings` possa ser sempre criado, mas `base_url`, `oidc.realm`,
`oidc.username`, `oidc.password` e `oidc.client_id` são obrigatórios (apenas
`oidc.scope` tem um valor predefinido útil, `openid`). As definições
obrigatórias são verificadas no arranque:

```python
def missing(self) -> list[str]:
    """Names of the mandatory settings that were not provided."""
    required = {
        "base_url": self.base_url,
        "oidc.realm": self.oidc.realm,
        "oidc.username": self.oidc.username,
        "oidc.password": self.oidc.password,
        "oidc.client_id": self.oidc.client_id,
    }
    return [name for name, value in required.items() if not value]

def check(self) -> None:
    """Raise SettingsError if a mandatory setting was not provided."""
    missing = self.missing()
    if missing:
        raise SettingsError(
            "Missing configuration: "
            + ", ".join(missing)
            + ". Set them in config.toml (next to main.py) or via environment variables."
        )
```

`Settings.missing()` lista os nomes das definições que não foram fornecidas e
`Settings.check()` lança `SettingsError` se alguma estiver em falta. O
`main.py` chama `settings.check()` antes de arrancar, imprime a mensagem e
termina com estado de saída 1.

---

# Argumentos de CLI

A análise de argumentos de linha de comandos é tratada em `args.py` usando o
`argparse.ArgumentParser` standard do Python:

```python
parser = ArgumentParser(
    prog="Bulk Things Eraser",
    description="...",
)

parser.add_argument("--namespaces", nargs="*", ...)
parser.add_argument("--query", type=str, ...)
parser.add_argument("-y", "--yes", action="store_true", ...)
```

`Bulk Things Eraser` é o nome mostrado por `--help` e nas mensagens de erro de
utilização. Três argumentos opcionais estão definidos:

| Argumento | Tipo | Descrição |
| -------- | ---- | ----------- |
| `--namespaces` | `nargs="*"` (zero ou mais strings) | Um ou mais namespaces pelos quais filtrar. Apenas os Things cujo `thingId` pertença a algum destes namespaces são eliminados. Se `--query` não for fornecido, **todos** os Things nos namespaces indicados são eliminados. |
| `--query` | `str` | Uma string de filtro Ditto RQL. Apenas os Things que correspondam ao filtro são eliminados. Quando combinado com `--namespaces`, é utilizada a interseção de ambos os critérios. Se `--namespaces` não for fornecido, atua em todos os namespaces visíveis para o utilizador OIDC. |
| `-y`, `--yes` | flag (`store_true`) | Ignora a confirmação interativa e elimina de imediato os Things encontrados. Obrigatório quando o programa não é executado a partir de um terminal interativo. |

Os valores analisados são devolvidos por `parse_args()` numa dataclass `Arguments`:

```python
@dataclass
class Arguments:
    namespaces: list[str]
    query: str | None
    yes: bool


def parse_args(argv: list[str] | None = None) -> Arguments:
    """Parse the command line. Exits with a usage error if no filter is given."""
    args = parser.parse_args(argv)

    # Blank values are not filters: ignore them.
    namespaces = [ns.strip() for ns in args.namespaces or [] if ns.strip()]
    query = (args.query or "").strip() or None

    # Without any filter there is nothing to select: do not delete anything.
    if not namespaces and not query:
        parser.error("at least one of --namespaces or --query must be provided")

    return Arguments(namespaces=namespaces, query=query, yes=args.yes)
```

Os valores em branco (`--namespaces` sem valores ou só com espaços, `--query ""`)
contam como não fornecidos. Se não restar nenhum namespace nem consulta,
`parser.error()` termina com um erro de utilização (estado de saída 2) antes de
qualquer pedido e antes de a configuração ser validada. Os textos de ajuda de
`--namespaces` e `--query` não dizem que pelo menos um deles é obrigatório.

`parse_args()` é usado em `main.py`, cujo bloco de entrada é:

```python
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    args = parse_args()

    try:
        settings.check()
    except SettingsError as e:
        sys.exit(f"{e}")

    try:
        exit_code = asyncio.run(main(args.namespaces, args.query, args.yes))
    except KeyboardInterrupt:
        logger.error("Interrupted by the user")
        exit_code = 130
    sys.exit(exit_code)
```

O `asyncio.run()` cancela a tarefa em curso quando recebe SIGINT e depois
levanta `KeyboardInterrupt`; o bloco `finally` de `main()` ainda fecha a sessão
HTTP e termina a sessão OIDC antes de a exceção chegar a este bloco.

Os logs (`INFO`, `WARNING`, `ERROR`) são escritos no erro padrão (stderr) no
formato `LEVEL: mensagem`. O resumo e o pedido de confirmação, bem como as
linhas `Deleting thing <thingId>`, são escritos na saída padrão (stdout) com
`print`.

---

# Interfaces

O conceito de `interface` neste programa não é o de uma interface
standard que define funções obrigatórias a implementar. É simplesmente a
definição do contacto com o mundo exterior — um módulo Python que contém
funções assíncronas que usam `aiohttp` para comunicar com um serviço
externo específico. Os módulos que comunicam com os serviços externos são
`oidc.py`, `search.py` e `delete.py`, enquanto `ditto.py` apenas constrói a
sessão HTTP usada pelos dois últimos. Cada uma destas interfaces está contida num único
ficheiro; partilham a classe `Auth`, que `search.py`, `delete.py` e `ditto.py`
importam de `oidc.py`.

Por uma questão de organização, espera-se que novos módulos de interface sejam
criados como novos ficheiros na raiz do projeto (seguindo o padrão existente de
`oidc.py`, `search.py`, `delete.py`), com um nome que permita o fácil
reconhecimento do propósito do módulo.

Adicionalmente, as funções ao nível do módulo que devolvem modelos seguem a
diretriz de serem tipadas com modelos Pydantic e devolverem `None` em erros HTTP
(em vez de lançar exceções): `get_tokens` e `refresh_token` em `oidc.py` e
`get_things` em `search.py` (`find_things` devolve igualmente `None` em caso de
falha). Estas tratam também `asyncio.TimeoutError` e erros de ligação. As funções
de eliminação e de logout devolvem um estado: `delete_thing` um `bool`,
`delete_things` um `int`, `delete_all` um `int` ou `None`, e `revoke_tokens`
sempre `None` (melhor esforço).

## Interface OIDC

A interface OIDC, definida em `oidc.py`, é responsável por interagir com
a instância Keycloak da infraestrutura para obter, atualizar e revogar tokens
OIDC.

Duas funções obtêm os tokens, `get_tokens()` e `refresh_token()`, e uma
terceira função pública, acrescentada posteriormente, termina a sessão:

- **`get_tokens()`** — Usa o tipo de concessão `password`
  (`grant_type=password`) para autenticar com o nome de utilizador,
  palavra-passe, ID do cliente, realm e âmbito configurados (o cliente é usado
  sem segredo). Faz um pedido POST para o endpoint `token` com dados de
  formulário codificados em URL. Analisa a resposta para extrair
  `access_token`, `refresh_token` e `expires_in` (segundos). Devolve um modelo
  `Tokens` com um `expiry` datetime calculado, ou `None` em caso de erro. Cada
  chamada cria o seu próprio `aiohttp.ClientSession` de curta duração.

- **`refresh_token(refresh_token)`** — Usa a concessão de atualização de token
  (`grant_type=refresh_token`) para obter um novo token de acesso antes de o atual
  expirar. Segue o mesmo padrão que `get_tokens()` mas usa o token de atualização
  fornecido em vez das credenciais do utilizador, e envia também o `scope`. Se a
  resposta não incluir um novo token de atualização, é mantido o anterior.
  Devolve um modelo `Tokens` ou `None`.

- **`revoke_tokens(refresh_token)`** — Termina a sessão OIDC enviando um pedido
  POST com `client_id` e `refresh_token` para o endpoint `logout`, o que invalida
  o token de atualização. É de melhor esforço: uma falha é apenas registada como
  aviso e a função devolve sempre `None`.

A função auxiliar `_endpoint(name)` constrói o URL dos três pedidos, e
`_request_tokens(data, fallback_refresh)` é o código partilhado por
`get_tokens()` e `refresh_token()`:

```python
def _endpoint(name: str) -> str:
    return (
        f"{settings.base_url}/auth/realms/{settings.oidc.realm}"
        f"/protocol/openid-connect/{name}"
    )
```

`_request_tokens` devolve `None` (depois de registar o erro) em erros de
ligação, erros HTTP, timeouts (`asyncio.TimeoutError`) e respostas inválidas
(`access_token` ou `expires_in` em falta, resposta sem token de atualização
quando não há um anterior para manter, tipos inesperados).

Sobre estas funções, a classe **`Auth`** mantém atualizados os tokens de uma
sessão:

- **`Auth.login()`** — Método de classe (`async`). Realiza a password grant
  (`get_tokens()`) e devolve uma instância de `Auth`, ou `None` se a
  autenticação falhar.
- **`Auth.headers`** — Propriedade que devolve o cabeçalho
  `Authorization: Bearer <token de acesso>`.
- **`Auth.ensure_fresh(session)`** — Atualiza o token de acesso se estiver
  prestes a expirar, isto é, se faltarem menos de `Auth.MARGIN`
  (`timedelta(seconds=30)`) para `tokens.expiry`. O novo token é definido na
  sessão com `session.headers.update(...)`. Devolve `False` se não foi possível
  renovar o token.
- **`Auth.logout()`** — Termina a sessão OIDC (chama `revoke_tokens()`).

## Interface Ditto

O módulo `ditto.py` tem uma função, **`open_session(auth)`**, que cria o
`aiohttp.ClientSession` partilhado para a API do Ditto, com `base_url` definido
como `{base_url}/api/2/` e o cabeçalho bearer obtido de `auth.headers`:

```python
def open_session(auth: Auth) -> aiohttp.ClientSession:
    """HTTP session for the Eclipse Ditto API, authenticated with the access token."""
    return aiohttp.ClientSession(
        base_url=settings.base_url + "/api/2/", headers=auth.headers
    )
```

Quem chama a função é responsável por fechar a sessão.

## Interface de Pesquisa

A interface de pesquisa, definida em `search.py`, é responsável por consultar
o endpoint Things-Search do Eclipse Ditto para encontrar Things que correspondam aos
critérios fornecidos.

A função de pesquisa é `get_things()`; `find_things()`, acrescentada
posteriormente, percorre com ela todas as páginas:

- **`get_things(session, namespaces, query, cursor)`** — Envia um pedido POST
  para `search/things` na `session` pré-autenticada (que já tem
  o token bearer e a URL base configurados). O corpo do pedido são dados de
  formulário codificados em URL contendo:
  - `fields=thingId` — Apenas o campo `thingId` é solicitado.
  - `namespaces=...` — Uma lista de namespaces separada por vírgulas (se fornecida).
  - `filter=...` — Uma string de filtro Ditto RQL (se fornecida).
  - `option=cursor(...)` — O cursor de paginação (se fornecido).

  Não é pedido nenhum tamanho de página, pelo que se aplica o predefinido do
  Ditto. Analisa a resposta JSON para extrair `items` (uma lista de objetos
  thing) e `cursor` (uma string ou null). Devolve um modelo `SearchResponse`, ou
  `None` em caso de erro HTTP, de ligação ou de timeout (que é registado).

- **`find_things(session, auth, namespaces, query)`** — Lista todos os Things
  correspondentes sem eliminar nada. Percorre as páginas: antes de cada uma
  chama `auth.ensure_fresh(session)` (incluindo antes da primeira), chama
  `get_things()` e acumula os identificadores; pára quando uma página não tem
  Things ou não tem cursor. Devolve a lista completa de `thingId`, ou `None` se
  não foi possível renovar o token ou se uma pesquisa falhou.

## Interface de Confirmação

O módulo `confirm.py` não comunica com nenhum serviço externo; interage com o
operador. Define `PREVIEW_SIZE = 10` e uma função:

- **`confirm_deletion(things, namespaces, query, assume_yes)`** — Devolve `True`
  se a eliminação puder prosseguir. Com `assume_yes` (`-y`/`--yes`) apenas
  regista `N thing(s) found, deleting (-y/--yes given)` e devolve `True`. Caso
  contrário, imprime o número de Things, os filtros (`(all)` se não houver
  namespaces, `(none)` se não houver consulta) e até `PREVIEW_SIZE`
  identificadores seguidos de `... and N more`. Se a entrada não for um terminal
  interativo (`sys.stdin.isatty()` é falso), regista um erro a pedir
  `-y/--yes` e devolve `False`. Caso contrário, pergunta
  `This cannot be undone. Delete these things? [y/N]:`, e apenas `y` ou `yes`
  (com qualquer capitalização) devolve `True`; qualquer outra resposta, uma
  resposta vazia ou o fim da entrada (`EOFError`) devolve `False`. Enquanto a pergunta é
  apresentada, o tratador de SIGINT por defeito é reposto
  (`signal.default_int_handler`; o asyncio substitui-o, o que faria o Ctrl+C
  esperar por Enter), pelo que o Ctrl+C interrompe o pedido de imediato: é
  impressa uma linha em branco e é devolvido `False`, como numa recusa. O
  tratador anterior é reposto no fim. O `main()` regista então
  `Aborted, nothing was deleted` e devolve 1; o bloco `finally` ainda termina a
  sessão OIDC.

## Interface de Eliminação

A interface de eliminação, definida em `delete.py`, é responsável por remover
Things do Eclipse Ditto através do envio de pedidos DELETE.

As duas funções de eliminação são `delete_thing()` e `delete_things()`;
`delete_all()`, acrescentada posteriormente, chama-as em lotes:

- **`delete_thing(session, thing)`** — Imprime `Deleting thing <thingId>` (com
  flush, antes do pedido, mesmo que depois falhe) e envia um pedido DELETE para
  `things/{thingId}` na `session` pré-autenticada, com o `thingId` codificado em
  URL (`quote(thing, safe=":")`). Regista e suprime qualquer
  `aiohttp.ClientError` (ex.: respostas 404 ou 403, através de
  `raise_for_status()`, ou erros de ligação) e `asyncio.TimeoutError` em vez de
  interromper o programa. Devolve `True` em caso de sucesso e `False` se o Thing
  não pôde ser eliminado.

- **`delete_things(session, things)`** — Itera sobre uma lista de strings `thingId`,
  chamando `delete_thing` para cada uma sequencialmente, e devolve quantas
  falharam. Não é utilizado paralelismo.

- **`delete_all(session, auth, things)`** — Elimina os Things em lotes de
  `BATCH_SIZE` (50), independentes das páginas da pesquisa. Antes de cada lote
  chama `auth.ensure_fresh(session)`; depois chama `delete_things()` e soma as
  falhas. Devolve o número de Things que não puderam ser eliminados, ou `None`
  se não foi possível renovar o token (os Things restantes não foram então
  eliminados):

```python
async def delete_all(
    session: ClientSession, auth: Auth, things: List[str]
) -> int | None:
    failed = 0
    for start in range(0, len(things), BATCH_SIZE):
        if not await auth.ensure_fresh(session):
            return None
        failed += await delete_things(session, things[start : start + BATCH_SIZE])
    return failed
```

---

# Orquestração

A lógica de orquestração reside em `main.py` (`main(namespaces, query,
assume_yes)`, que devolve o estado de saída) e segue este pseudocódigo:

```
auth ← Auth.login()
if auth is None: return 1

session ← open_session(auth)     # ClientSession(base_url/api/2/, headers=Bearer)
try:
    things ← find_things(session, auth, namespaces, query)
    #   loop: ensure_fresh → get_things(cursor) → accumulate, until no cursor
    #   (no DELETE is issued here)
    if things is None: return 1
    if things is empty: return 0

    if not confirm_deletion(things, namespaces, query, assume_yes): return 1

    failed ← delete_all(session, auth, things)
    #   for each batch of BATCH_SIZE = 50: ensure_fresh → delete_things
    if failed is None: return 1
finally:
    close session
    auth.logout()

if failed > 0: return 1
return 0
```

Detalhes importantes:

- A pesquisa e a eliminação são duas fases separadas: `find_things()` obtém
  primeiro todas as páginas e mantém os identificadores em memória, e só depois
  da confirmação os Things são eliminados. A lista é um instantâneo: os Things
  criados entretanto não são eliminados, e os que tenham desaparecido são
  contados como eliminações falhadas.
- A expiração do token é verificada com `Auth.ensure_fresh()` antes de cada
  página de pesquisa e antes de cada lote de 50 eliminações. O token de acesso
  é considerado válido se `datetime.now(timezone.utc) + Auth.MARGIN <
  tokens.expiry` (`MARGIN` é 30 segundos); caso contrário, é renovado com o
  token de atualização e os cabeçalhos da sessão são atualizados.
- Se `Auth.login()` devolver `None`, ou se uma renovação do token falhar
  (`ensure_fresh()` devolve `False`), a execução termina com estado de saída 1,
  uma vez que a autenticação é um requisito obrigatório. Uma pesquisa falhada
  também termina a execução com estado de saída 1 (nada eliminado).
- Um `DELETE` falhado não interrompe a execução: é registado e contado, e
  `main()` termina com estado de saída 1 e a mensagem
  `N thing(s) could not be deleted`. Se a execução parar antes porque não foi
  possível renovar o token entre dois lotes, `delete_all()` devolve `None`,
  `main()` regista `Stopping, the remaining things were not deleted` e esse
  resumo não é dado.
- O bloco `try`/`finally` garante que, depois de a sessão ter sido aberta, a
  sessão HTTP é fechada (libertando a pool de ligações) e a sessão OIDC é
  terminada com `auth.logout()`, em todos os caminhos de saída, incluindo uma
  confirmação recusada, erros e uma interrupção com Ctrl+C. Antes de a sessão existir (falha de
  autenticação), não há nada a fechar.
- Apenas os erros de cliente do `aiohttp` e `asyncio.TimeoutError` são
  apanhados. Outras exceções (por exemplo, um corpo de resposta que não seja
  JSON válido) não são tratadas e produzem um traceback.

---

# Dependências e instalação

O projeto requer Python 3.13 ou superior (`requires-python = ">=3.13"` em
`pyproject.toml`). As dependências de execução declaradas em `pyproject.toml`
são `aiohttp`, `pydantic-settings` (que traz o `pydantic`, importado
diretamente pelo código) e `argparse`; o grupo `dev` acrescenta `ruff` e `ty`.
O código usa o módulo `argparse` da biblioteca padrão, pelo que o pacote
`argparse` indicado em `pyproject.toml` é redundante.

A forma recomendada de as instalar é o [uv](https://docs.astral.sh/uv/):

```bash
cd namespace_eraser
uv sync
cp config.toml.example config.toml
uv run main.py --namespaces example
```

O `uv sync` cria o `.venv` e instala as versões bloqueadas (`uv.lock`),
incluindo o grupo de desenvolvimento. O repositório disponibiliza também um
ambiente [devenv](https://devenv.sh/) (`devenv.nix`, `devenv.yaml`) que executa
`uv sync` automaticamente. O projeto não tem `requirements.txt` nem
`[build-system]`, pelo que não é instalável com `pip install .`: o programa é
executado a partir do diretório do projeto com `uv run main.py` (ou
`python main.py` num ambiente onde as dependências estejam instaladas).

---

# Adições posteriores ao manual entregue

Em relação ao capítulo do Namespace Remover do Manual do Programador entregue
(D2.A, capítulo 9), a versão atual acrescenta:

- **Confirmação.** Num terminal, os comandos desse manual passam a mostrar um
  resumo do que foi encontrado e a pedir confirmação antes de eliminar; a
  resposta `y` ou `yes` continua.
- **`-y`/`--yes`.** Salta a pergunta. É obrigatória em execução agendada (cron
  ou CronJob) e em qualquer execução sem terminal: sem ela nada é eliminado e o
  estado de saída é 1.
- **Primeiro pesquisar, depois eliminar.** Todas as páginas de resultados são
  pesquisadas antes da primeira eliminação, e as Things são depois eliminadas em
  grupos de 50.
- **Renovação do token.** O token é verificado antes de cada página de pesquisa e
  antes de cada grupo de eliminações, e renovado quando faltam menos de 30
  segundos.
- **Fim de sessão.** Em todos os caminhos de saída depois da autenticação, a
  sessão HTTP é fechada e a sessão OIDC é terminada.
- **Análise de argumentos.** O `main.py` chama `parse_args()`, que devolve uma
  dataclass `Arguments`, em vez de usar `parser.parse_args()` diretamente.
- **Definições.** `OidcSettings` é um `BaseModel` simples, pelo que variáveis
  soltas como `USERNAME` não são lidas, e o `config.toml` é localizado através de
  `CONFIG_FILE`, seja qual for o diretório de lançamento.
- **Módulos.** Foram acrescentados `confirm.py` e `ditto.py`, bem como a classe
  `Auth` em `oidc.py`.
