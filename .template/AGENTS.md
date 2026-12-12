# Reglas del template

Este archivo lo gestiona el template y llega con `/sync`. No lo edites en el
proyecto: un cambio local se fusiona con las correcciones y, si chocan, queda con marcadores de conflicto.
Las convenciones propias del proyecto van en `AGENTS.md`.

## Toolchain

`scripts/bootstrap.py` instala el toolchain pinneado en `.tools/` y escribe `.tools/env.sh`. Los pins están en `scripts/pins.json`. Se lanza con el lanzador de cada sistema:

```sh
scripts\bootstrap.cmd     # Windows, cmd o PowerShell
sh scripts/bootstrap.sh  # Linux
```

- No hace falta Git Bash ni tener Python: si no hay Python 3.8+, el lanzador de Windows descarga uv (con SHA256) e instala Python en `.tools/python`.
- Idempotente; `--force` reinstala las herramientas.
- Verifica el SHA256 de cada descarga.
- Instala uv, Semgrep 1.188.0 (con sus reglas fijadas por commit), Trivy 0.77.0 y gitleaks 8.30.1. Para Python usa el del sistema si es 3.12.x; si no, instala 3.12.16 en `.tools/python`. Nunca usa un Python que uv gestione fuera de `.tools/`.
- `SDC_CACHE` fija dónde se guardan las descargas compartidas entre proyectos (binarios, caché de uv y base de Trivy). Por defecto es `${XDG_CACHE_HOME:-$HOME/.cache}/opencode-sdc`. Fíjala si `$HOME` es de solo lectura o no existe (contenedor, CI).
- `.tools/` está en `.gitignore`: un clon limpio necesita el bootstrap antes de commitear.
- Volver a correrlo después de mover el repo: `.tools/python-path` y `.tools/env.sh` guardan rutas absolutas.

## Verificación

`checks.json` define los comandos del proyecto:

```json
{
  "test": ["uv", "run", "pytest", "-q"],
  "lint": [["ruff", "check", "."], ["ruff", "format", "--check", "."]],
  "typecheck": []
}
```

- `scripts\check.cmd` (Windows), `sh scripts/check.sh` (Linux) o `python scripts/check.py` corre los que estén definidos. Exit 0 si pasan, 1 si falla alguno, 2 si no hay ninguno.
- Cada check es una lista de argumentos (un comando) o una lista de listas (varios comandos en orden; se detiene en el primero que falla). `[]` o `""` = sin configurar. No hay shell: nada de `&&`, `|`, `>` ni variables `$VAR`.
- `"python"` es el Python del toolchain; los demás ejecutables se buscan en `.tools/bin` y en el PATH.
- `checks.json` es del proyecto: el template no lo sincroniza.

## Seguridad

Los scripts encuentran el toolchain solos (`.tools/bin`). Con un Python 3.8+ en el PATH basta `python scripts/<script>.py`. Sin él, usa el lanzador genérico, que busca Python o instala uno en `.tools/python`:

```sh
scripts\run.cmd security_review.py   # Windows
sh scripts/run.sh security_review.py # Linux
```

Revisión SAST con Semgrep:

```bash
python scripts/security_review.py
```

- Por defecto escanea solo los archivos cambiados respecto a `HEAD`.
- `--base origin/main` para revisar una rama o PR.
- `--all` para escanear el repo completo.
- `--path src/api` para una ruta puntual.
- `--fail-on ERROR` para que devuelva código 1.
- `--config p/default` para usar las reglas del registro (necesita red); por defecto usa las reglas fijadas en `.tools/rules/semgrep/`.
- Si faltan las reglas, sale con 2: ejecuta el bootstrap.
- JSON en `.security/semgrep.json`.

En cada code review: correr el script y triagear los ERROR y WARNING antes de cerrar. No escanear el repo completo dentro del loop de implementación.

## CVE (Trivy)

```bash
python scripts/cve_review.py
```

- Por defecto reporta HIGH y CRITICAL. `--severity MEDIUM,HIGH,CRITICAL` para ampliar.
- `--fail-on` devuelve código 1 si hay CVEs.
- JSON en `.security/trivy.json`.
- La primera corrida descarga la base de vulnerabilidades.
- `--offline` no actualiza la base de Trivy; si no hay base en caché, sale con 2.
- `.trivyignore` en la raíz del proyecto suprime CVEs concretos; es del proyecto y no se sincroniza. Cada ID lleva encima una línea de comentario con el motivo y una fecha de revisión, por ejemplo `# no se alcanza el código afectado; revisar 2027-03-01`.
- Revisar CVEs después de cambiar dependencias o lockfiles, no en cada edición.

## Secretos (gitleaks)

```bash
python scripts/secrets_review.py
```

- Sin argumentos escanea el directorio actual; `--staged` escanea solo lo staged.
- `--fail-on` devuelve código 1 si encuentra un secreto.
- JSON en `.security/gitleaks.json`.
- `.gitleaks.toml` extiende las reglas por defecto y permite `.tools`, `.security` y salidas generadas.
- `.env` y `.env.*` están en `.gitignore` (excepto `.env.example`).

## CI

`.github/workflows/template-checks.yml` corre en push a `main` y `develop` y en cada PR:
bootstrap, `check.py`, gitleaks, Semgrep (`--all --fail-on ERROR`) y Trivy (`--fail-on`).

- El hook local se puede saltar; el CI no. Proteger la rama principal exigiendo este check.
- Falla mientras `checks.json` esté vacío: definir los comandos reales es el primer paso.
- Para añadir jobs propios, crear otro workflow. Este archivo lo gestiona el template.

## Hook de pre-commit

- `scripts/bootstrap.py` activa el hook (`core.hooksPath=scripts/hooks`) si el directorio es un repo git. Es configuración local: cada clon nuevo lo activa con el bootstrap. A mano: `python scripts/install_hooks.py`.
- El hook es un envoltorio de `sh` que git ejecuta con su propio `sh` (también en Windows, sin `sh` en el PATH) y delega en `scripts/pre_commit.py`.
- gitleaks, Semgrep y Trivy escanean el contenido staged, no el working tree.
- Bloquea el commit si gitleaks detecta un secreto o Semgrep reporta ERROR.
- Corre Trivy y bloquea si hay HIGH o CRITICAL cuando se stagea un lockfile o manifest de dependencias.
- Si falta el toolchain, el hook falla cerrado y pide el bootstrap (`scripts\bootstrap.cmd` o `sh scripts/bootstrap.sh`).
- Bloquea el commit si un archivo staged conserva marcadores de conflicto de `/sync`.
- Bypass: `SKIP_SECURITY=1` o `git commit --no-verify`. Decir el motivo si se usa.

## Archivos del template

- `.template-manifest` lista los archivos que gestiona el template.
- `/sync` informa de `create`, `update`, `merge`, `conflict` y `orphan`. Con `--apply` copia lo que el proyecto no editó y fusiona (`merge`) lo que sí editó cuando los cambios no chocan. Si chocan, deja el archivo con marcadores `<<<<<<< local`, `=======` y `>>>>>>> template`: resuélvelos antes de commitear.
- `orphan` es un archivo que el template dejó de gestionar: `/sync` no lo borra.
