# pr-guard

> **Semana:** 27 · **Core:** `llm-dev-core` 1.7.0

Revisa un pull request en busca de claves y secretos y deja un comentario con lo que
encontró.

## Problema

Un secreto que entra en un PR ya está en GitHub. Borrarlo en el commit siguiente no lo quita
del historial, y mirar solo el resultado final lo da por limpio.

## Demo

```bash
uv sync
uv run pr-guard review owner/repo#12          # ensayo: muestra el comentario, no publica
uv run pr-guard review owner/repo#12 --post   # publica o actualiza un único comentario
```

Usa `GITHUB_TOKEN` o, si no está definido, la sesión de `gh`. Sale 0 sin hallazgos, 1 con
hallazgos y 2 si no pudo revisar.

## Arquitectura

```
pr-guard review
  ├─ gh_app: líneas añadidas en el resultado y en cada commit
  ├─ secure_base: qué es un secreto (decide el código)
  ├─ llm_client: una sugerencia (sin valores, rutas ni nombre del repo)
  └─ gh_app: un comentario que se actualiza, solo con --post
```

El modelo no decide nada: si falla, el aviso sale igual sin la sugerencia.

## Recicla de

| Módulo | Uso |
|---|---|
| `gh-app` | leer el PR y mantener el comentario (nace aquí) |
| `secure-base` | detectores de secretos |
| `llm-client` | la llamada de la sugerencia |
| `schema-validate` | la sugerencia valida contra `triage-note-v1` |
| `cache-ratelimit` | caché y ritmo delante del proveedor |
| `test-kit` | dataset congelado y replay sin red |

## Limitaciones

- No detecta secretos sin un nombre o formato reconocible.
- No revisa binarios ni los mensajes de commit.
- Solo ve lo que sigue en el PR: tras un force push, lo anterior ya no aparece.
- El comentario dice dónde está el hallazgo; en un repo público, cualquiera puede leerlo.
- Se ejecuta a mano: aún no es una GitHub App.

## Roadmap

- [x] Revisión del resultado y del historial, con comentario único (sem. 27)
- [ ] Ejecución automática al abrir un PR
