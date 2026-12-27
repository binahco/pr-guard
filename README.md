# pr-guard

> **Semana:** 27 · **Core:** `llm-dev-core` 1.7.0

Revisa los cambios de prompts de un pull request y deja un comentario con lo que falta.

## Problema

Un prompt es código, pero cambiarlo no rompe nada a la vista: se puede editar el texto sin
subir la versión, o hacer pasar un cambio quitando casos de prueba.

## Demo

```bash
uv sync
uv run pr-guard review owner/repo#12          # ensayo: muestra el comentario, no publica
uv run pr-guard review owner/repo#12 --post   # publica o actualiza un único comentario
```

Usa `GITHUB_TOKEN` o, si no está definido, la sesión de `gh`. Sale 0 sin hallazgos, 1 con
hallazgos y 2 si no pudo revisar.

## Qué avisa

| Si en el PR… | Aviso |
|---|---|
| cambia el texto de un prompt y no su `version` | la versión sigue igual |
| los casos de `eval:` faltan o son de otra versión | actualizar el dataset |
| cambia el texto y no hay nada nuevo en `cassettes/` | regrabar respuestas |
| un dataset pierde casos o exigencias, o se borra | se está pidiendo menos |

## Arquitectura

```
pr-guard review
  ├─ gh_app: archivos del PR, antes y después
  ├─ rules: las reglas (decide el código)
  ├─ llm_client: resumen de qué cambia en el prompt (sin secretos: secure_base)
  └─ gh_app: un comentario que se actualiza, solo con --post
```

El modelo no decide nada: si falla, el aviso sale igual sin el resumen.

## Recicla de

| Módulo | Uso |
|---|---|
| `gh-app` | leer el PR y mantener el comentario (nace aquí) |
| `llm-client` | la llamada del resumen |
| `schema-validate` | el resumen valida contra `change-note-v1` |
| `secure-base` | quita secretos antes de enviar y de publicar |
| `cache-ratelimit` | caché y ritmo delante del proveedor |
| `test-kit` | dataset congelado y replay sin red |

## Limitaciones

- Solo revisa pull requests: lo que se sube directo a `main` no pasa por aquí.
- Parte de esto ya lo detecta un CI con replay (versión del dataset, cassettes viejos).
- Un reemplazo legítimo de casos también se avisa: el comentario pide revisarlo, no bloquea.
- Que haya algo nuevo en `cassettes/` no prueba que sea la respuesta de ese prompt.
- Espera frontmatter `id`, `version`, `schema`, `eval` y prompts bajo `prompts/`.
- Se ejecuta a mano: aún no es una GitHub App.

## Roadmap

- [x] Reglas de cambio de prompt con comentario único (sem. 27)
- [ ] Ejecución automática al abrir un PR
