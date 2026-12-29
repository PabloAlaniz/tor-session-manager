# Cómo contribuir

¡Gracias por querer mejorar **tor-session-manager**! Esta guía explica cómo reportar problemas, proponer cambios y preparar un pull request.

Al participar aceptás el [Código de Conducta](CODE_OF_CONDUCT.md).

## Antes de empezar

- **Bugs:** abrí un issue con el formulario [Reporte de bug](https://github.com/PabloAlaniz/tor-session-manager/issues/new?template=bug_report.yml). Incluí la salida de `tor-session status`: resuelve la mitad de los diagnósticos.
- **Ideas o features:** abrí un issue con el formulario [Propuesta de feature](https://github.com/PabloAlaniz/tor-session-manager/issues/new?template=feature_request.yml) antes de escribir código grande, así acordamos el enfoque.
- **Vulnerabilidades:** **no** abras un issue público. Seguí la [Política de Seguridad](SECURITY.md).
- Buscá primero entre los [issues existentes](https://github.com/PabloAlaniz/tor-session-manager/issues) para no duplicar.

### Alcance del proyecto

La librería existe para usos legítimos (scraping ético, investigación, testing de privacidad, pentesting autorizado; ver el README). No se aceptan cambios cuyo propósito principal sea evadir controles de seguridad con fines abusivos, saltear autenticación o facilitar ataques a terceros.

## Entorno de desarrollo

Requisitos: Python 3.11 o superior, git y [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/<tu-usuario>/tor-session-manager.git
cd tor-session-manager
uv sync --all-extras             # crea .venv con las dependencias de uv.lock
```

**No hace falta tener Tor corriendo para los tests:** corren contra un puerto de control y un proxy SOCKS5 falsos, sobre sockets locales, sin tocar la red.

Los tests de `tests/integration` usan el binario `tor` de verdad y son opcionales:

```bash
TSM_TOR_INTEGRATION=1 uv run pytest tests/integration                     # puerto de control, sin red
TSM_TOR_INTEGRATION=1 TSM_TOR_NETWORK=1 uv run pytest tests/integration   # además, la red Tor real
```

La CI corre el primero en cada PR y el segundo una vez por semana (`tor-network.yml`).

Los parsers que leen texto de afuera (respuestas del puerto de control, líneas de bridge) también
se prueban con fuzzing guiado por cobertura. Corre en Linux x86_64 con Python 3.12 a 3.14:

```bash
uv sync --group fuzz
uv run python fuzz/fuzz_parsers.py -max_total_time=60
```

La CI lo corre cuando un PR toca esos parsers y una vez por semana (`fuzz.yml`).

## Checks locales

Son los mismos que corre la CI (`.github/workflows/ci.yml`, Python 3.11 a 3.15):

```bash
uv run pytest --cov=tor_session_manager --cov-report=term-missing   # tests
uv run ruff format .                                               # formato
uv run ruff check --fix .                                          # lint y orden de imports
uv run mypy                                                        # tipos
uv run python tools/gen_api.py --check                             # docstrings de la API pública
```

Opcional: `uvx pre-commit install` corre ruff y mypy antes de cada commit.

## Convenciones

- **Ramas:** creá una rama desde `main` con un nombre descriptivo (`fix/rotacion-timeout`, `feat/pool-async`, `docs/...`).
- **Commits:** mensajes claros que expliquen el *por qué*, no solo el *qué*.
- **Título del PR:** en formato [Conventional Commits](https://www.conventionalcommits.org/es/) (`feat: ...`, `fix: ...`, `docs: ...`). Los PRs se mergean con squash, así que el título es el commit que queda en `main` y el que define la próxima versión y el changelog. La CI lo verifica.
- **Tests:** todo código nuevo o bug corregido viene con su test en `tests/`. Si arreglás un bug, el test debería fallar sin tu fix.
- **Compatibilidad:** el código tiene que funcionar en Python 3.11.
- **Dependencias:** evitá sumar dependencias obligatorias; si son necesarias, que sean un extra opcional en `pyproject.toml` (como `async`). Si tocás dependencias, commiteá también el `uv.lock` actualizado.
- **API pública:** si cambiás o agregás algo de la API o de la CLI, actualizá la documentación (`docs/`) en el mismo PR. Evitá romper compatibilidad; si es inevitable, explicalo en el PR.
- **Sitio de documentación:** las páginas están en `docs/` y la referencia de la API sale de los docstrings. Para verlo localmente: `npm ci` y `npm run docs:dev` (necesita Node 24). La CI construye el sitio en cada PR y falla si un enlace interno no lleva a ninguna página.
- **Idioma:** la documentación está en español (`docs/`) y en inglés (`docs/en/`, mismas páginas): si cambiás una, actualizá la otra en el mismo PR. Lo mismo con `README.md` y `README.en.md`. Los issues y PRs se aceptan en cualquiera de los dos idiomas; el código, los nombres y los docstrings van en inglés.

## Pull requests

1. Hacé fork y trabajá en una rama propia.
2. Corré los checks locales.
3. Abrí el PR contra `main` completando el template.
4. La CI tiene que pasar en verde. Puede haber pedidos de cambios en la revisión: es parte normal del proceso.

PRs chicos y enfocados se revisan más rápido que uno grande que toca muchas cosas.

## Releases

Son automáticas. [release-please](https://github.com/googleapis/release-please) mantiene abierto un PR con la próxima versión y el `CHANGELOG.md`, calculados a partir de los títulos de los PRs mergeados (`feat` sube la minor, `fix` la patch). Cuando el maintainer mergea ese PR, el workflow `publish.yml` crea el tag y el GitHub Release y sube el paquete a PyPI. No bumpees la versión ni edites el changelog en tu PR.

Ese PR lo abre el workflow con su propio token, así que sus checks quedan esperando a que el maintainer apruebe las corridas ("Approve and run") antes de poder mergearlo.

## ¿Dudas?

Abrí un issue con la pregunta. ¡Gracias por contribuir! 🧅
