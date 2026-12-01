# Verificación del registro web de canciones — 1 de diciembre de 2026

Rama: `feat/song-catalog-registration`, creada desde `main` en `94816c0`. Las comprobaciones de la implementación se realizaron antes de publicarla para revisión, exclusivamente en `soundgraph-test`, con API en `127.0.0.1:18080`. El proyecto `soundgraph-dev` se conservó en el puerto 8000 con sus contenedores y volúmenes existentes. La semilla no se modificó. La renovación local posterior de la credencial editorial se describe al final de este registro.

## Resultados reales

| Comprobación | Resultado final observado |
| --- | --- |
| `python -m pytest -p no:cacheprovider -q tests/unit` dentro de tools aislado | 84 aprobadas, 1.62 s. Incluye 14 casos nuevos de validación, identidad, duplicados y fallos parciales simulados. |
| `python -m pytest -p no:cacheprovider -q tests/integration` con `SOUNDGRAPH_ISOLATED_TEST=1` | 25 aprobadas, 6.12 s. Incluye cuatro casos nuevos contra MongoDB y Neo4j reales. |
| `python tests/http/test_catalog.py` | 14 aprobadas, 195.356 s. Hereda las 11 pruebas HTTP anteriores y añade tres de alta, autorización y recuperación. |
| `node --test tests/unit/frontend_access.test.cjs` | 2 aprobadas; regresión del acceso web. |
| `node --check frontend/assets/app.js`, `git diff --check` | Sin errores. |
| Auditoría `scripts.check_references` después del registro web | Referencias entre motores sin incidencias. |
| Servicios aislados al finalizar | API, PostgreSQL, MongoDB y Neo4j saludables. |
| OpenAPI exportado | 19 operaciones en 12 rutas. |

Son 125 casos automatizados distintos aprobados, además del recorrido de navegador. La primera ejecución HTTP detectó un campo adicional en el resumen de canciones existentes. Se corrigió sin relajar la prueba: los resúmenes disponibles conservan `{songId,title}` y solo los pendientes incorporan `registrationStatus`. La suite HTTP completa volvió a ejecutarse y aprobó los 14 casos.

Las pruebas de integración verificaron seis solicitudes simultáneas con la misma clave, seis solicitudes con claves distintas sobre una misma identidad, rechazo de duplicados de la semilla, ocultación de fichas pendientes y recuperación concurrente con un reintento. La suite HTTP detuvo únicamente Neo4j de pruebas, comprobó `202`, ficha y guardado rechazados mientras estaba pendiente, reinició la API y confirmó recuperación automática al volver Neo4j. Los fallos de cada escritura MongoDB y del marcado final se inyectaron en las pruebas unitarias; no se simularon como cortes reales de MongoDB.

## Recorrido real desde la interfaz

Se utilizó el navegador integrado contra el entorno aislado, sin Swagger ni solicitudes directas para crear la canción:

1. Acceso por **Demo / Editor**, perfil Editor y código local.
2. **Editorial → Agregar canción**.
3. Título `Prueba web de catálogo — diciembre`, artista `Artista de prueba web`, crédito adicional `Compositora de prueba` con función `compositora`.
4. Nota `Canción registrada desde el formulario web para verificar persistencia.` y fuente `Verificación local aislada del 1 de diciembre de 2026`.
5. **Registrar canción**: mensaje de éxito, catálogo actualizado y marca «Recién registrada».
6. Recarga completa: la canción siguió en el catálogo. **Editar notas** conservó artista, nota y fuente.
7. Nuevo formulario con el título y artista en mayúsculas y espacios exteriores: mensaje de duplicado; el formulario conservó los datos.

La comprobación de solo lectura en las bases devolvió identificador `c-c1aa4eda2ce949c1b3a9952421a5850e`, una ficha, dos créditos, un nodo y cero relaciones `ESCUCHÓ`. Después se retiraron únicamente ese nodo, ficha y reserva creados por la prueba, y se limpió su borrador en la pestaña. La suite de integración final se ejecutó sobre el estado de semilla restaurado.

La verificación de navegador se realizó en escritorio. No representa una prueba exhaustiva de todos los tamaños de pantalla o navegadores. El formulario reutiliza los componentes y estilos existentes, sin cambios de CSS.

## Archivos de la implementación

- [Rutas y recuperación durante el ciclo de vida](../../backend/main.py).
- [Modelos de entrada y respuesta](../../backend/schemas.py).
- [Repositorio de fichas y grafo](../../backend/repositories/music.py).
- [Nuevo repositorio de reservas](../../backend/repositories/song_registrations.py).
- [Nuevo servicio de catálogo](../../backend/services/catalog.py).
- [Formulario, reintentos y catálogo web](../../frontend/assets/app.js).
- [Pruebas unitarias nuevas](../../tests/unit/test_catalog.py).
- [Pruebas de integración nuevas](../../tests/integration/test_catalog_registration.py).
- [Pruebas HTTP nuevas y regresión heredada](../../tests/http/test_catalog.py).
- [README](../../README.md), [contrato OpenAPI](../api/openapi.json) y [guía API](../api/README.md).
- [Arquitectura](../arquitectura.md), [catálogo de operaciones](../catalogo-operaciones.md), [entregables](../entregables.md), [mapa del proyecto](../mapa-del-proyecto.md) y [propuesta](../propuesta.md).
- [Nueva guía de registro](../registro-canciones.md) y este registro de verificación.

## Prueba personal

Con los servicios aislados activos, abre `http://127.0.0.1:18080/`, entra como Editor y sigue **Editorial → Agregar canción**. Usa un título y artista nuevos. Confirma el mensaje, recarga y abre la ficha. Repetir título y artistas debe mostrar el conflicto sin crear otra canción. La nueva canción no recibirá escuchas ni aparecerá por sí sola en las recomendaciones.

El puerto 8000 sigue sirviendo la imagen anterior de desarrollo. Para revisar esta ampliación utiliza el puerto 18080. No es necesario reconstruir desarrollo ni aplicar migraciones a sus datos para efectuar esta revisión.

## Revisión previa a publicación y renovación de credencial

Se inspeccionaron los 19 archivos de la ampliación, tanto cambios versionados como archivos nuevos. No se encontraron valores de las credenciales locales, firmas conocidas de tokens o claves privadas, archivos temporales ni configuraciones privadas entre los archivos a publicar. `.env` y `.env.demo` permanecen ignorados y fuera de Git. Se comprobó la compilación de los archivos Python modificados y la sintaxis JavaScript.

Por autorización expresa, el código editorial anteriormente expuesto en registros se trató como comprometido. Se sustituyó únicamente `DEMO_CODE_EDITOR` en el archivo local ignorado, generando un nuevo secreto de 24 bytes con `secrets.token_hex(24)`, el mismo mecanismo del inicializador existente. No se incluyó su valor en comandos, registros publicados, commits ni documentación. Se recrearon únicamente las API de desarrollo y pruebas para cargar la configuración renovada; no se reconstruyó la imagen de desarrollo ni se modificaron volúmenes.

Se caducaron las sesiones previas del editor mediante una actualización de su fecha de expiración, sin eliminar filas: dos sesiones vigentes en desarrollo y quince en pruebas. Se verificó que el código anterior devuelve `401`, las sesiones editoriales anteriores quedan rechazadas, el nuevo código permite entrar y una sesión de Ana permanece válida en cada entorno. Los códigos de Ana, Sofía y Perfil nuevo y las sesiones de los otros perfiles se conservaron. No se modificaron contraseñas de las bases ni contenido del catálogo o playlists durante esta renovación.

La repetición previa a publicación encontró cuatro canciones en el entorno de pruebas anterior; la prueba histórica de semilla exige exactamente tres. Se conservó ese contenido y se creó `soundgraph-test-publication-942c00fb`, con volúmenes nuevos y puerto 18081. Allí volvieron a aprobarse las 84 pruebas unitarias (1.76 s) y las 25 de integración (8.96 s), además de las dos JavaScript. Para la suite HTTP se utilizaron copias temporales externas al repositorio que cambian exclusivamente el nombre del proyecto, el puerto y la raíz de ejecución; se mantienen las pruebas y sus aserciones.

Una primera repetición HTTP en ese proyecto nuevo observó un timeout de resolución DNS durante la parada de Neo4j y una respuesta `202` entre cuatro solicitudes concurrentes, junto con otras tres respuestas ya confirmadas para el mismo identificador. Esta respuesta pendiente conserva el trabajo y está contemplada por el contrato; la prueba esperaba confirmación inmediata de las cuatro. Para repetir en condiciones estables se fijó únicamente en la API aislada la resolución de `neo4j` a la dirección de su contenedor y se preparó la consulta de creación con `MERGE` sobre un nodo de semilla existente. No se modificaron la configuración versionada, los límites temporales ni las aserciones de las pruebas.

La repetición HTTP final aprobó los 14 casos en 153.594 segundos. Sumada a las 84 unitarias, 25 de integración y dos JavaScript, la verificación previa a publicación confirma nuevamente los 125 casos distintos aprobados. Las incidencias intermedias quedan registradas arriba; los tiempos de la primera verificación se conservan en la tabla inicial. La rama se publica para revisión en cuatro commits separados por backend, interfaz, pruebas y documentación, sin integrar a `main`.
