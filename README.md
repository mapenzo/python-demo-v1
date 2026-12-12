# Proyecto

## Qué es

Describe aquí qué hace el proyecto y para quién. Este archivo es tuyo: el template lo crea una vez y no lo sobrescribe.

## Requisitos

Ejecuta el bootstrap una vez para instalar el toolchain (uv, Python, Semgrep, Trivy y gitleaks) en `.tools/`:

```sh
sh scripts/bootstrap.sh
```

## Comandos

```sh
bash scripts/check.sh
```

Ejecuta los comandos de `checks.json` (test, lint y typecheck). Sale con 0 si todo pasa.

## Seguridad

- El hook de pre-commit ejecuta gitleaks, Semgrep y Trivy sobre los cambios en stage.
- La CI (`.github/workflows/template-checks.yml`) repite las comprobaciones y no se puede saltar con `--no-verify`.

## Template

Las reglas y los scripts vienen del template y se actualizan con `/sync` desde OpenCode. Los archivos gestionados se listan en `.template-manifest`.
