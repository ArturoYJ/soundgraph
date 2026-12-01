# API REST local de SoundGraph

- Swagger UI: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).
- Especificación OpenAPI: [http://127.0.0.1:8000/openapi.json](http://127.0.0.1:8000/openapi.json) · [exportación para compartir](openapi.json).
- Comprobación de las tres dependencias: `GET /health/ready` → `200 {"status":"ok"}` o `503 service_unavailable`. Swagger UI usa los recursos web por defecto de FastAPI; el contrato JSON y la API no dependen de ellos.

## Probar la demo en Swagger

1. Levanta los motores y aplica la semilla siguiendo el [README](../../README.md).
2. En **Sesión → POST /api/v1/demo/sessions → Try it out**, usa `profileId: p-ana-main` y el valor local de `DEMO_CODE_ANA` que se creó en `.env.demo`. No pegues el código en el repositorio, una captura, el cartel o Stitch.
3. Ejecuta **GET /api/v1/recommendations** en el mismo navegador y origen. El navegador envía automáticamente la cookie que recibió al entrar; no escribas la cookie en **Authorize**.
4. Usa **PUT /api/v1/playlists/{playlistId}/tracks/{songId}** con `pl-ana-demo` y `c-cream`. El primer guardado nuevo devuelve `201`; si ya existía devuelve `200` con la misma posición. Consulta **GET /api/v1/playlists/{playlistId}** para verificar que quedó guardada.
5. Si solo quieres volver al estado inicial sin borrar bases, quita esa pista con **DELETE /api/v1/playlists/{playlistId}/tracks/{songId}**. Cierra sesión mediante **DELETE /api/v1/demo/sessions/current**.

## Contrato para el frontend

Mismo origen; cookie opaca temporal, `HttpOnly`, `SameSite=Strict` y revocada en SQL al cerrar sesión. Se comprueba el origen de las mutaciones de navegador. Es una demo HTTP local, **no** una autenticación para producción; no publiques el puerto ni las credenciales. El usuario/rol y la propiedad se comprueban desde PostgreSQL, no desde los datos de la interfaz.

| Método y ruta bajo `/api/v1` | Entrada y salida |
| --- | --- |
| `POST /profiles` | `{displayName}` de 1–100 caracteres tras recorte, sin rol ni ID → `201 {profileId,displayName,role,accessCode,graphPending}` y sesión. Rol siempre `listener`. Guarda el código completo: se devuelve solo al crear. |
| `POST /sessions` | `{code}` personal completo → `201` con perfil y cookie. Código incorrecto → `401`; el nombre no autentica. |
| `POST /demo/sessions` | `{profileId, code}` → `201` con `{profileId, displayName, role}` y cookie |
| `GET /demo/sessions/current`, `DELETE /demo/sessions/current` | Perfil actual `200` o cierre `204` |
| `GET /recommendations?limit=10` | `200 {items:[{song, affinity}], partial}`. Límite 1–25; `song={songId,title,editorial}`. |
| `GET /playlists`, `GET /playlists/{playlistId}` | `200 {items}` o `{playlistId,name,trackCount,tracks:[{songId,position,song}]}`; una ficha faltante se representa con `song:null`. |
| `POST /playlists`, `PATCH /playlists/{playlistId}`, `DELETE /playlists/{playlistId}` | `{name}` para crear `201` o renombrar `200`; eliminar `204`. |
| `PUT /playlists/{playlistId}/tracks/{songId}`, `DELETE /playlists/{playlistId}/tracks/{songId}` | Guardar sin cuerpo → `{playlistId,songId,position,created}`, `201/200`; quitar `204`. |
| `PUT /playlists/{playlistId}/track-order` | `{songIds:[...]}` con la permutación exacta de las pistas presentes → `204`. |
| `GET /songs` | Solo editor: `200 {items:[{songId,title}], nextAfter}`. Orden por identificador, cursor `after`, límite 1–50 (20 predeterminado). |
| `POST /songs` | Solo editor; cabecera obligatoria `Idempotency-Key` con UUID hexadecimal con guiones. `{title,editorial:{credits:[{name,role}],notes?:[{text,source}]}}` → `{songId,status}`. `201` creada en ambos motores, `200` reintento completado, `202` pendiente. `409` duplicado o clave reutilizada con otros datos. |
| `GET /songs/{songId}/editorial` | Solo editor: `200` con ficha real o `404 song_not_found`. |
| `PATCH /songs/{songId}/editorial` | `{notes:[{text,source}]}` → ficha actualizada, solo rol editorial. Sustituye la sección de notas, sin modificar créditos o título. |

Los errores gestionados usan `{code,message}` y, para validación de campos, pueden añadir `fields`. Códigos útiles: `invalid_credentials`, `session_required`, `invalid_origin`, `editor_required`, `playlist_not_found`, `song_not_found`, `invalid_input`, `invalid_track_order`, `service_unavailable`, `song_duplicate`, `idempotency_conflict`, `artist_required`.

El alta requiere al menos un crédito con rol `artista`; límites y recuperación se describen en [Registro de canciones](../registro-canciones.md). Las canciones existentes conservan el formato de listado anterior. Solo las pendientes incorporan `registrationStatus: "pending"`; las fichas pendientes devuelven `404` al abrirse o guardarse y no se hidratan en recomendaciones. La recuperación automática completa MongoDB y Neo4j sin crear escuchas ni sobrescribir fichas. Para comprobar alta y toda la regresión HTTP, ejecuta `python tests/http/test_catalog.py` en el entorno aislado descrito abajo.

**Consistencia:** PostgreSQL verifica la sesión y posee las playlists; Neo4j devuelve candidatos; MongoDB hidrata fichas en bloque. Se omiten recomendaciones con ficha ausente y se marca `partial: true`. Guardar valida un identificador existente y escribe en una sola transacción SQL. El bloqueo de la fila de playlist serializa operaciones concurrentes sobre sus pistas; las altas repetidas no cambian la posición. La edición de notas escribe únicamente en MongoDB. El formulario carga la ficha al abrirse y envía la sección completa de notas; si dos editores guardan sobre una misma ficha, prevalece la última escritura, sin control de versiones.

## Perfiles personales y fallos parciales

La cookie, recuperación de sesión y cierre existentes sirven para ambos tipos de perfil. `GET /demo/sessions/current` nunca devuelve el código. Los códigos de demostración siguen en la configuración local; los personales se guardan como SHA-256 de un secreto aleatorio de alta entropía en `personal_access`. El alta no admite ID ni rol.

La identidad y sesión se confirman primero en PostgreSQL. Después se hace `MERGE` del nodo de perfil en Neo4j y solo entonces se limpia `graph_pending`. Un fallo parcial conserva la identidad y devuelve `201` con `graphPending: true`. Entrar con el código o consultar recomendaciones reintenta la sincronización sin duplicar nodos. Si la dependencia sigue caída, recomendaciones devuelve `503`, nunca un vacío simulado; las playlists siguen disponibles si PostgreSQL funciona. Dos altas con igual nombre crean identidades independientes.

La salud verifica la consulta real de recomendaciones, incluida su preparación en frío y su timeout. H07 mantiene la exigencia de que la primera recomendación funcione tras recuperar salud; no se relaja su aserción.

## Prueba HTTP aislada

```sh
export SOUNDGRAPH_API_PORT=18080
docker compose -p soundgraph-test up -d --wait postgres mongo neo4j
docker compose -p soundgraph-test build tools api
docker compose -p soundgraph-test run --rm --no-deps tools
docker compose -p soundgraph-test up -d --no-deps --wait api
python3 tests/http/test_api.py
docker compose -p soundgraph-test down
unset SOUNDGRAPH_API_PORT
```

La prueba requiere el proyecto `soundgraph-test` publicado en loopback en el puerto 18080. Inserta registros temporales, retira/restaura una ficha y detiene/reinicia el Neo4j **de pruebas**, nunca el de desarrollo.
