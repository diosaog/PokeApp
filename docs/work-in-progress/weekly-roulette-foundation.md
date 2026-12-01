# Base oculta de la ruleta semanal

## Alcance aprobado

El propietario pide el 2026-12-01 preparar una apertura aleatoria de estilo caja
de Counter-Strike, con cinta horizontal, sonidos originales y efectos según
rareza, integrada visualmente con PokeApp. Los cuatro tiers son **común, raro,
épico y legendario**. Recompensas y porcentajes se decidirán después; no hay
ninguna tabla de premios o probabilidad de producción aprobada.

Límite explícito: no colocar todavía la función en ningún lugar visible de la
aplicación. Se prepara código funcional y comprobable de forma aislada y se sube
al repositorio, sin activar aperturas ni entregar recompensas reales.

Lo anterior ya está publicado: [Rivales, replays y cap del paste](rivals-replays-paste-cap.md),
fuentes `917cc15` / `5a0f579`, cierre `65ddc71`; API `7f10d3f0`, web `b71d3bed`,
SQL 001–093 sin pendientes. Esta base no debe cambiar esa experiencia publicada.

## Decisiones de base

- El servidor determina el resultado. La cinta solo anima una recompensa ya
  confirmada; detener, omitir, cerrar o recargar la animación no debe producir
  otro sorteo ni otro premio.
- Configuración versionada, sin valores de producción por defecto. Los pesos
  de los tiers se expresan como enteros exactos y deben sumar el total acordado;
  cada tier con peso positivo necesita un catálogo válido. No se inventan los
  porcentajes que el propietario decidirá después.
- Aleatoriedad criptográfica y control semanal del servidor; idempotencia,
  conservación del recibo y restricción única para impedir varias aperturas
  simultáneas de la misma semana. La adjudicación futura se separa de la
  animación mediante una salida persistente pendiente, sin un consumidor activo.
- Política provisional, **no activada**: una apertura por entrenador y semana
  natural, desde el lunes a las 00:00 en Europe/Madrid. Es global por entrenador
  para que cambiar de temporada no conceda otra apertura. Se podrá ajustar antes
  de conectar la función; no es una regla pública aprobada ni un cron programado.
  El prototipo comprueba participación activa en una Liga activa; la elegibilidad
  definitiva también debe confirmarse antes de activarlo.
- Sonidos sintetizados originales, sin archivos de CS; respetan volumen y silencio
  de PokeApp y solo se desbloquean mediante interacción. Parar/desmontar limpia
  sonidos y temporizadores. Movimiento reducido conserva el resultado.
- No se añaden compras, pagos, precios ni un botón para adquirir más giros.

## Frontera de publicación

El componente no se importa desde App, navegación, rutas ni estilos globales.
No se monta un endpoint nuevo en la API pública. El SQL necesario para probar la
persistencia permanece como **propuesta sin aplicar**, fuera de la carpeta de
migraciones operativas; no ocupa el número 094, no cambia el bootstrap ni abre
una ventana de publicación SQL. Los catálogos de demostración existen solo en
fixtures privados de validación local.

Antes de activar la ruleta harán falta recompensas, pesos definitivos, política
semanal confirmada, revisión/aplicación del SQL, conexión de las entregas y una
ubicación visible autorizada por el propietario. La configuración incompleta
mantiene la apertura deshabilitada y no consume la semana.

## Estado y validación

CÓDIGO PREPARADO / VALIDADO, distribución exclusivamente en Git;
**NO ACTIVADO NI VISIBLE**. Base `65ddc71`, rama `claude/net-friendship-discord`.
Los archivos ajenos preexistentes y el documento protegido permanecen intactos.

## Implementación

- `app/domain/weekly_roulette.py`: cuatro tiers, catálogos inmutables, pesos
  enteros exactos de tiers y de cada recompensa, sorteo con `secrets.randbelow`,
  ventanas semanales y errores explícitos si faltan datos de zona horaria.
- `app/application/weekly_roulette.py` y el repositorio homónimo: preparación,
  confirmación, lectura y recuperación por actor verificado y clave persistente.
  El servidor normaliza fechas a UTC canónico y devuelve un catálogo público sin
  pesos privados ni referencias de entrega.
- `supabase/v2/proposals/weekly_roulette.sql`: propuesta **sin aplicar**, con
  configuración inicialmente deshabilitada, versiones inmutables, tickets,
  recibos semanales globales, alias por solicitud y salida de entrega pendiente.
  Serializa por entrenador y revalida calendario/configuración en la transacción;
  el recibo y la instrucción pendiente se guardan juntos. No tiene un consumidor
  que conceda moneda, objetos o cambios de partida.
- `web/src/features/weekly-roulette/`: componente y contratos aislados, cinta de
  seis segundos con aceleración/desaceleración, aguja centrada, revelación por
  rareza, omisión y movimiento reducido. La recuperación de otra configuración
  muestra el recibo autoritativo; una apertura histórica no dispara una nueva
  celebración. Cambiar de pestaña detiene sonido y movimiento.
- `roulette-sound.ts`: Web Audio original, whoosh, ticks por cruce real y cuatro
  acordes de revelación. Contexto diferido al clic, volumen/silencio compartidos,
  límite de voces, compresor y limpieza. El permiso de audio nunca bloquea el
  resultado visual y el cambio a «revelado» conserva la cola de su acorde.
- `requirements-roulette.txt`: dependencia independiente `tzdata==2026.4`,
  necesaria también en Windows sin base IANA del sistema. No cambia los requisitos
  actuales de la API; debe incorporarse al runtime al conectar la función.

Los únicos porcentajes, nombres y referencias de ejemplo están en tests/harness
privados. El componente vacío permanece deshabilitado. No se crean premios reales,
giros reales, filas de producción ni rutas públicas.

## Verificación realizada el 2026-12-01

- Revisión Python ampliada: 166 pruebas PASS; suite final específica del núcleo
  y la ocultación: 17 PASS (incluye la comprobación añadida de `tzdata` sin TZPATH).
- Web completa: 496 pruebas en 54 archivos PASS. TypeScript, build de producción
  y formato de todos los archivos nuevos PASS.
- PostgreSQL local real, 001–093 más propuesta: 15 grupos PASS. Incluye dos
  dispositivos concurrentes, respuesta perdida tras commit, recuperación después
  de cambiar/deshabilitar configuración, versión/horario cambiado, ticket caducado,
  horario de verano/invierno, cambio de año y temporada, metadatos/entropía
  inválidos, RLS/grants y conservación de todas las filas anteriores.
  Solo fixtures: tres versiones, siete recibos y siete entregas pendientes;
  **cero escrituras de producción y cero recompensas concedidas**.
- Playwright privado: 17 escenarios PASS en 1440/390 px; ocho aperturas reales de
  seis segundos, las cuatro rarezas, centro exacto a menos de un píxel, doble clic,
  reintento con la misma clave, recuperación, skip, movimiento reducido, resize,
  visibilidad y siguiente semana del servidor. Dos repeticiones específicas de
  Legendario comprueban además que la cola de audio sigue sonando tras revelar.
- Edge/OfflineAudioContext real: cinco clips generados, sin clipping ni llamadas
  a API. Duraciones audibles aproximadas de revelación: común 0,33 s, raro 0,59 s,
  épico 0,95 s y legendario 1,38 s. Revisión visual directa de capturas: PASS.
- Prueba de invisibilidad posterior al build: **los 148 paths de la API y los 27
  artefactos web públicos mantienen exactamente sus contratos/hashes anteriores**.
  Las URLs del prototipo responden 404 en la API; migraciones operativas hasta 093
  y `PENDING=[]`. Ningún import en App, navegación, estilos globales ni contenedor.

Comandos reproducibles:

```powershell
$env:PYTHONPATH='tests;.'
.venv-api/Scripts/python.exe -m unittest test_weekly_roulette test_weekly_roulette_hidden
.venv-api/Scripts/python.exe -m tools.validate_weekly_roulette_sql --output data/validation/weekly-roulette-foundation/sql-report.json
cd web
npm run test
npm run test:e2e -- weekly-roulette-hidden.spec.ts
```

El harness de navegador solo intercepta HTML de prueba en una instancia Vite
loopback, importa el componente/CSS reales y nunca importa App. Los servidores
temporales se cerraron. La API y web públicas conservan las versiones verificadas
de la entrega anterior; esta preparación se sube a Git, sin desplegar/activar un
prototipo ni aplicar su SQL.

Evidencia privada, excluida de Git:

- `data/validation/weekly-roulette-foundation-2026-12-01/`: baseline, verificación
  de ocultación posterior al build y logs Python/web.
- `data/validation/weekly-roulette-foundation/sql-report.json`: SQL local.
- `data/validation/weekly-roulette-2026-12-01/`: 13 capturas, medición PCM y helper
  reproducible de audio offline. Los nombres «Muestra…» no son premios propuestos.

Vista solicitada con objetos de ejemplo (2026-12-01): común gris `#a3a3a3`,
raro azul `#5f9dff`, épico morado `#a68bff` y legendario amarillo `#ffcc3d`.
Las tres capturas del componente real, su helper y la comprobación de colores
están en `data/validation/weekly-roulette-preview-2026-12-01/`, excluidos de Git.
Baya Zidra, Lupa, Master Ball y los demás objetos aparecen únicamente en ese
harness privado para ilustrar el diseño; no constituyen un catálogo activo,
porcentajes definitivos ni entregas. Cero peticiones a la API, cero errores de
navegador y sin desbordamiento en móvil durante esta vista.
