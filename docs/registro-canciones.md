# Registrar canciones desde Editorial

## Uso

1. Entra en **Demo / Editor**, selecciona **Editor** y usa tu código local de editor. No compartas las credenciales.
2. Abre **Editorial → Agregar canción**.
3. Completa título y artista principal. Añade créditos con nombre y función si corresponde. Cada nota editorial añadida requiere texto y fuente; puedes registrar sin notas.
4. Pulsa **Registrar canción**. El servidor genera un identificador `c-` seguido de 32 caracteres hexadecimales.
5. Al confirmar ambas bases, aparece el mensaje de éxito y el catálogo se consulta de nuevo, en la página que contiene la canción, marcada como recién registrada. Recarga para comprobar su persistencia. Puedes abrir **Editar notas** para consultar la ficha.

El título admite 1–160 caracteres; cada crédito, nombre de 1–160 y función de 1–100. Hasta 20 créditos y 20 notas por alta. Cada nota admite texto de 1–1000 y fuente de 1–200. Se recortan los espacios de los campos y no se aceptan valores obligatorios vacíos. Las fuentes son referencias de texto, no necesariamente URL.

Se considera duplicada la combinación de título y conjunto de artistas, normalizados con Unicode NFKC, sin diferencias de mayúsculas ni espacios repetidos. El orden de artistas no cambia la identidad. El mismo título con otro artista se permite; versiones con igual título y artistas no se distinguen en este modelo. La comprobación incluye el catálogo anterior y las reservas concurrentes de la nueva ruta. Las cargas administrativas directas y la semilla no usan estas reservas: no deben utilizarse para eludir la regla de duplicados durante las altas web.

## Pendientes, errores y recuperación

Si Neo4j falla después de guardar la ficha, el alta devuelve `202` y la interfaz indica **Sincronización pendiente**. No significa que la canción esté disponible. El catálogo la muestra marcada y sin edición; no se puede guardar en playlists ni hidratar como recomendación hasta confirmar la operación. Usa **Actualizar catálogo** para consultar su estado, o reintenta desde el formulario. La recuperación no requiere mantenerlo abierto.

La aplicación conserva en `sessionStorage` el último formulario enviado y su clave de idempotencia. Al recargar y volver a **Agregar canción** puede recuperarlo. Es un borrador de esa pestaña, no una credencial. Un error de red no demuestra que el servidor haya rechazado el alta: reintentar sin cambiar los datos conserva la clave y no crea otra canción. Cambiar los datos genera un intento nuevo. Una canción ya registrada con otra clave produce un conflicto de duplicado; no se sobrescribe.

La colección auxiliar `soundgraph.song_registrations` conserva la identidad normalizada (hash como `_id`), clave de solicitud con índice único, identificador, datos originales y estado. No se cambia el validador de `songs`. Las reservas y fichas nuevas se escriben con confirmación de journal. PostgreSQL se utiliza para autorizar la sesión; no se añaden tablas ni filas de canción allí.

El orden es: reserva persistente → ficha MongoDB mediante `$setOnInsert` → nodo Neo4j mediante `MERGE` → estado confirmado. Una tarea de la API revisa hasta diez pendientes por lote, con pausa de 15 segundos entre lotes y tiempos de espera de los drivers. Los intentos se ordenan por su último intento para evitar que un registro bloquee a los demás. Al reiniciar se vuelve a consultar la colección. Solicitudes y recuperadores simultáneos pueden repetir estos pasos: nunca degradan un estado confirmado ni reemplazan fichas editadas. No se borran datos como compensación. No se promete atomicidad distribuida.

Si MongoDB impide confirmar la reserva, la respuesta es `503`; si no se puede terminar una operación ya reservada, se conserva para recuperación. Si se pierde una confirmación final, la repetición de `MERGE` y del marcado final converge al mismo identificador. Las operaciones pendientes no tienen caducidad automática: no se elimina una reserva que podría corresponder a una escritura ya confirmada.

## Recomendaciones

Registrar no crea escuchas, perfiles ni pistas de playlist. Para recomendarla a alguien debe existir otro perfil con una escucha compartida que haya escuchado esa canción, y el destinatario no debe haberla escuchado. La selección y sus límites no cambian. Un perfil nuevo sin escuchas sigue sin recibir recomendaciones por este mecanismo.

## Pruebas aisladas

Los resultados de la ejecución y el recorrido real de navegador se encuentran en la [verificación del 1 de diciembre](evidence/2026-12-01-registro-canciones.md).

Las pruebas nuevas están en `tests/unit/test_catalog.py`, `tests/integration/test_catalog_registration.py` y `tests/http/test_catalog.py`. Esta última hereda y ejecuta toda la regresión HTTP existente, además de autorización, concurrencia, persistencia y recuperación después de reiniciar API y Neo4j. Solo admite `soundgraph-test` en `127.0.0.1:18080` y modifica exclusivamente registros temporales creados por las pruebas.

Después de arrancar y cargar el proyecto de pruebas siguiendo la [guía HTTP](api/README.md#prueba-http-aislada):

```powershell
docker compose -p soundgraph-test run --rm --no-deps tools python -m pytest -p no:cacheprovider -q tests/unit
docker compose -p soundgraph-test run --rm --no-deps -e SOUNDGRAPH_ISOLATED_TEST=1 tools python -m pytest -p no:cacheprovider -q tests/integration
node --test tests/unit/frontend_access.test.cjs
python tests/http/test_catalog.py
```

Las pruebas de integración esperan el estado de semilla y deben ejecutarse antes de registrar canciones manualmente en ese entorno. No ejecutes las pruebas de fallo ni las suites que escriben datos sobre desarrollo. No uses `down -v` ni cambies credenciales de volúmenes existentes.
