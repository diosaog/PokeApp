# Rivales, replays y cap del paste

## Autorización y alcance

El propietario aprobó las tres maquetas el 2026-12-01: «perfecto, mete eso
directamente, asi me encanta». Se implementan en la aplicación existente y se
publican después de validar SQL, API, web y navegación. Las estadísticas de las
maquetas eran ejemplos: la aplicación utiliza los resultados reales de la liga
seleccionada.

- Liga incorpora la pestaña **Rivales**, con selector de entrenador, balance
  total, victorias y derrotas contra todos los demás participantes, y acceso a
  sus enfrentamientos. Los encuentros pendientes o anulados no son derrotas.
- Las tarjetas de enfrentamiento abren su replay en una pestaña del navegador;
  si falta, permiten adjuntar el archivo HTML descargado de Pokémon Showdown.
  Un lápiz discreto permite corregir el archivo. Registrar/cambiar el ganador
  conserva una acción independiente: subir una replay no modifica el resultado.
- Los dos contendientes y Administración pueden adjuntar o corregir una replay.
  Los lectores de la liga pueden verla. Las jornadas cerradas mantienen sus
  archivos durante toda la temporada. La última corrección del propietario
  prevalece: **se eliminan todas las replays al terminar la liga completa**, no
  al cerrar una jornada. Resultados, clasificación e historial de Rivales se
  conservan.
- «Generar Poképaste» del equipo actual de Liga normaliza todos los niveles al
  cap de la jornada actual, también los inferiores al cap. Jornada 2: nivel 44.
  Solo cambia el texto generado/copiado; no escribe el SAV ni altera Pokémon,
  Team Locks, objetos, habilidades, movimientos, IVs o EVs almacenados. La copia
  personal sin contexto de Liga conserva sus niveles reales.

## Estado de trabajo

PUBLICADO / VERIFICADO. Base: `e5a7e47`, rama `claude/net-friendship-discord`.
Implementación `917cc15`; integración del paste con la copia personal mostrada y
cierre de publicación SQL en `5a0f579dc1afc08c490264558ce03270d0fa47ff`.
Última publicación verificada antes de este trabajo: SQL 001–092, API
`9b8ad621`, web `92114175`, Launcher 0.26.19. La publicación y las pruebas de esta
fase se registrarán aquí; una maqueta o un test con respuestas interceptadas no
se considera verificación real de producción.

Se mantienen intactos los archivos ajenos preexistentes y el documento protegido
`docs/pokeapp-guia-completa-pestanas-y-producto.md`. No se repite ninguna compra,
corrección de Iker ni operación de juego para validar estas funciones.

## Decisiones técnicas

Las replays se importan como log de combate y metadatos: no se ejecuta el HTML
adjuntado. La reproducción usa una página reconstruida con el reproductor oficial
de Showdown y una dirección no listada que funciona al abrir el navegador desde
Launcher. La sustitución invalida la dirección anterior. El cierre completo de
la temporada elimina el contenido de forma transaccional.

Fuente del formato HTML: [BattleLog.createReplayFile](https://github.com/smogon/pokemon-showdown-client/blob/master/play.pokemonshowdown.com/src/battle-log.ts).
El log está en `script.battle-log-data`, con barras escapadas; el reproductor
se carga desde `https://play.pokemonshowdown.com/js/replay-embed.js`.

El cap se obtiene del contexto de la jornada actual del servidor, sin confiar
en un número enviado por el navegador. Los caps de la normativa vigente son
30, 44, 58 y 82 para las cuatro jornadas. Si no existe un cap aplicable, no se
inventa uno.

## Validación y publicación

Verificaciones del 2026-12-01 sobre estas fuentes:

- 150 pruebas Python de replays, paste, lecturas, Liga, ciclo de temporada,
  esquema y puerta de publicación: PASS.
- Suite completa de web: 444 pruebas, 51 archivos: PASS. Ocho comprobaciones
  de navegador anteriores de Liga/resultados y seis nuevas de las tres funciones
  en 1440/390 px: PASS. TypeScript y compilación de producción: PASS.
- Formato de todos los archivos web modificados: PASS. El chequeo global
  también detectó incidencias de formato anteriores en archivos ajenos; no se
  reformatean incidentalmente y los archivos modificados se verifican por separado.
- Revisión visual de capturas reales de los componentes en escritorio y móvil,
  incluido el ajuste de los nuevos paneles al ancho de la hoja móvil: PASS.
- Reproductor oficial real cargado en Edge sobre documento generado con CSP:
  combate sintético reproducido hasta el ganador, sprites cargados, cero errores
  JavaScript y cero peticiones fallidas. La CSP bloquea una prueba de capacidad
  de eventos inline de jQuery 1.11, sin afectar a reproducción ni controles; no
  se autoriza ejecución inline para evitar ese aviso de la dependencia.
- PostgreSQL 001–093: ocho grupos de permisos, CAS, recuperación, retención y
  conservación de hechos: PASS. Dos pruebas de concurrencia reales: una sola
  primera subida vence y finalizar espera la subida antes de retirar su archivo.
- Respaldo fresco de V2 (`uwleqeuzsveqlugugzba`), 132 tablas restauradas exactas;
  ensayo 092 → 093 con 18 comprobaciones: PASS. Las 110 tablas anteriores de
  datos públicos, sombra y Storage permanecen idénticas. Sin nuevos permisos de
  navegador; bootstrap y actualización producen el mismo esquema.

093 APLICADA UNA VEZ / VERIFICADA: `20261201001227`.
Código publicado en `917cc15`, con SHA-256 de la migración
`aa9bf536648e650016adc40ff240c64e9537b0614cd0b52de09608679273357c`.
Lectura remota posterior: las 110 tablas existentes conservan sus hashes,
`match_replays` está vacía y no se modifica ningún objeto anterior del catálogo.
RLS forzada; tabla y RPC inaccesibles a `anon`/`authenticated`. Cuatro hallazgos
nuevos del Advisor, todos INFO (tabla privada sin políticas de navegador, dos
FK de auditoría sin índice e índice nuevo todavía sin uso). Cero ERROR/WARN
nuevos. Las herramientas de publicación quedan cerradas en 001–093, sin pendientes.
Ensayo y respaldo privados en
`%LOCALAPPDATA%/PokeApp-migration-evidence/rivals-replays-093/`; capturas y logs
locales en `data/validation/rivals-replays-cap-2026-12-01/` y comprobación SQL en
`data/validation/replays-093-sql.json` (todos excluidos de Git).

El preflight identificó una pata de transferencia anterior ya adjudicada pero
sin liberar: `13b0101f-481d-4257-843f-7d9351c2f81b`, creada el 2026-11-28.
Se aceptó expresamente su presencia mediante `--in-flight-ok` tras comprobar
que ya estaba en el respaldo ensayado; no se modificó ni se liberó esa operación.
No había entregas reservadas ni jornadas abiertas.

La comprobación del perfil real encontró una copia personal de Pokémon Y seis
segundos más reciente que la de Liga. Se corrigió el recorrido real del perfil:
el paste de su participante aplica el cap también a esa copia mostrada, mantiene
su origen y verifica participante activo, juego vinculado y jornada en el servidor.
El parámetro opcional `season_id` no permite elegir nivel, entrenador ni equipo exportado.
La exportación personal fuera de Liga mantiene sus niveles reales. Se añadieron
cinco pruebas Python de ese contexto y pruebas del perfil; los dos casos de
navegador del paste ahora reproducen expresamente una copia personal más nueva,
con identidad y niveles distintos de la copia de Liga.

## Publicación comprobada

- SQL 093: `20261201001227`, aplicada una sola vez. No pendientes.
- API Railway: `7f10d3f0-6aed-4118-af9e-450d073f3bdb`, SUCCESS. Paquete nuevo
  exportado del commit `5a0f579`, 371 archivos permitidos con manifiesto de hashes;
  nunca se subió el directorio de trabajo completo.
- Web Cloudflare: `b71d3bed-6bb7-421d-8635-3aad60a3c829`, 100 %. HTML, los 24
  recursos JS/CSS y configuración pública coinciden con la compilación local.
- Launcher estable 0.26.19 y verificador sin cambios; esta fase no precisa un
  instalador nuevo.

Verificación pública final: 136 comprobaciones PASS, 45 solicitudes de API
contadas, incluidas 23 lecturas del navegador; cero errores JavaScript y cero
comandos o renovaciones de sesión desde el navegador. Se utilizó exclusivamente
el acceso vigente de Anto en Launcher, leído mediante DPAPI y pasado en memoria,
sin guardar tokens ni iniciar sesión con credenciales de prueba.

Se comprobaron los balances reales de los seis entrenadores, historial y modal de
replay en J1 cerrada, lápiz de edición y límites de permisos; vista de escritorio
y móvil sin desbordamientos. El perfil real elige la copia personal de Y más
reciente: sus seis Pokémon salen a nivel 44 en el paste contextual de J2. Las
identidades, fechas y todos los niveles observados de ambas copias siguen iguales,
incluido Clefable a nivel 46 en la partida. El export personal sin contexto sigue
sin cap. Los dos POST de vista previa solo analizaron un archivo sintético y un
HTML inválido (200/422): no se adjuntó ningún combate de prueba ni se cambió
ningún resultado; la lista real de replays sigue vacía para los jugadores.

La primera pasada recibió un 503 aislado en `/v1/me/pc`, recuperado por los
reintentos existentes del cliente, y por ello falló su condición estricta de
cero respuestas fallidas. El registro del servidor confirma esa respuesta, sin
una causa interna registrada; no se atribuye a un motivo no verificado. La pasada
completa posterior pasó todas las condiciones con sus 23 lecturas de navegador
correctas. Se conserva `public-verification-first.json` junto al reporte final.

Evidencia privada de publicación en
`data/validation/rivals-replays-cap-2026-12-01/public-verification.json` y capturas
`public-*.png`. Versiones anteriores: API `9b8ad621-30e0-475f-a5f8-ad7b72082e4f`,
web `92114175-25b5-476c-ac6d-7e2b67f67480`. Cualquier corrección SQL posterior
es aditiva: no reaplicar ni modificar la 093.

## Compatibilidad con salidas de la sala (2026-12-01)

Dos descargas reales se rechazaban con `REPLAY_INVALID_PLAYERS`: al abandonar
la sala, Showdown añade `|player|p1|` / `|player|p2|`, también después de `|win|`.
El [servidor oficial, `onLeave`](https://github.com/smogon/pokemon-showdown/blob/master/server/room-battle.ts)
emite ese aviso de presencia con nombre vacío. El parser lo confundía con una
identidad inválida.

Se omite únicamente ese aviso de cuatro campos, nombre exactamente vacío y
asiento p1/p2 previamente identificado. Se conservan las identidades del combate
y se retira el aviso del protocolo del reproductor. También permite salir y
volver con la misma identidad durante la partida. Los nombres contradictorios,
asientos desconocidos, campos extra, archivos incompletos y acciones después
del resultado siguen rechazándose. No se relajan los controles de HTML.

Verificación local: 18 pruebas de replays/ocultación PASS, incluidas tres nuevas
regresiones con victoria, empate, reconexión y entradas inválidas. Los cinco
HTML reales de Descargas pasan también la ruta HTTP de vista previa (200),
usando el parser y servicio reales: `diosjoc` contra `PICHABRAVA69` (15 turnos)
y `ByVisan` contra `kekonhete17` (21 turnos) incluidos. Los hashes de los cinco
originales permanecen iguales. Evidencia local excluida de Git:
`data/validation/replay-player-departures-2026-12-01/downloads-local.json`.
Sin cambios SQL, de frontend, resultados o adjuntos de los jugadores.

Corrección PUBLICADA / VERIFICADA: fuente `929c000`, API Railway
`58095a84-f116-4fa3-897d-895a2823bf29` SUCCESS (rollback `7f10d3f0`). Paquete
permitido de 374 archivos exportado del commit, con manifiesto de hashes. Los
cinco originales pasan la vista previa de la API publicada con HTTP 200 y sus
nombres, turnos y ganador correctos. Las listas de adjuntos y resultados se
leen antes/después y conservan sus hashes; los archivos originales y el
contenido de la sesión vigente permanecen iguales. No se inicia/renueva sesión
ni se guarda ningún replay de prueba. Reporte privado:
`data/validation/replay-player-departures-2026-12-01/downloads-live-after.json`.
Contrato de API (148 paths), 27 artefactos web públicos y ventana de migraciones
001–093 sin cambios; ruleta todavía oculta y propuesta SQL sin aplicar.
