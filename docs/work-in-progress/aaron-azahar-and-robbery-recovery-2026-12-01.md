# Aaron: arranque de Azahar; Samu: entrega automática del robo

## Aaron — resuelto y confirmado por el propietario

Tras comprar Piedra Noche y Fósil Pluma en Pokémon Y, Azahar mostraba pantalla
negra y Windows «no responde». La copia anterior y posterior a la entrega
se descargaron por lectura desde Storage y se comprobaron sus hashes.

La entrega del fósil se reproduce exactamente: `2bf82a2f…` → `dd7c85df…`,
415232 bytes. Solo cambian cinco bytes: ID/cantidad del fósil y checksum de
la mochila. La lectura completa de entrenador, Pokémon y progreso coincide.
El parser y verificador nativo aceptan ambos archivos. Una repetición con el
motor físico real sobre una copia desechable deja solo `main`, sin residuos,
y permite abrirlo en exclusiva después de aplicar y tras diez reconciliaciones.

El log de Aaron identifica Azahar 2126.2, OpenGL y Radeon RX 9070 XT; avanza
hasta cargar módulos del juego y no muestra un error de guardado. El log no
demuestra por sí solo el punto exacto del bloqueo ni un defecto de caché.
Se pidió cambiar únicamente la API gráfica de ese juego a Vulkan. El propietario
confirmó «listo, arreglado» el 2026-12-01. No se modificaron su SAV, compras,
fósil ni ROM, y no hizo falta publicar una corrección de PokeApp para ese caso.

Evidencia privada: `data/incidents/aaron-fossil-2026-12-01/`.

## Samu — corrección publicada; retirada física pendiente de su Launcher

La regla del propietario se mantiene: un robo adjudicado no requiere solicitud,
consentimiento ni aceptación. Una incidencia la gestiona Administración.

Lectura real de la autorización `13b0101f-481d-4257-843f-7d9351c2f81b`, creada
el 28 de noviembre: robo `COMPETITIVELY_ADJUDICATED`, receptor verificado y
lado de Samu `DONOR_PHYSICAL_PENDING`, sin claim, sin begin ni resultado físico.
El propietario indica que Samu usa la última versión (0.26.19 al iniciar este
trabajo). No se presupone que una comprobación local equivalga a completar su
retirada física real.

Se identificó un bloqueo reproducible de reanudación: un binding pendiente
puede pausar las lecturas normales; si falta el recibo local en caché, la
comparación con `save_identity(None)` lo confunde con otra partida. Además,
la lista de nube pausada puede impedir descubrir/reanudar la obligación.
La interfaz aún ofrece «Aplicar ahora» con confirmación en ciertos estados y
el actualizador 0.26.19 aplaza también obligaciones que todavía no comenzaron.

El arreglo se verifica con el camino autenticado de control, la identidad de
los bytes locales actuales y el plan del servidor. Se conservan las comprobaciones
de emulador cerrado, copias, juego/entrenador, bytes, progreso más reciente y
prueba del verificador. Los robos adjudicados muestran entrega automática,
sin botones de aceptación. No hay migración ni cambios de reglas competitivas.

Un cliente antiguo ya bloqueado puede necesitar instalar la actualización una
vez desde «Descargar Launcher»; no se debe falsear una obligación ni su recibo
para desbloquear el actualizador. No es una reinstalación para toda la Liga.

Evidencia privada de lectura inicial:
`data/validation/robbery-auto-recovery-2026-12-01/live-before.json`.

Preparada la versión 0.26.20. Validación de fuentes: 92 pruebas Python PASS
(90 de entrega/recuperación y dos de ocultación de ruleta), 500 web PASS y
54 Node PASS. Cinco comprobaciones de navegador correctas, incluida descarga
en escritorio/móvil. La prueba antigua de canje usaba un vale retirado por
086/087; se actualizó al blindaje vigente y se acotaron avisos duplicados.
No se reactivó ese vale ni se cambió su comportamiento de producto.

La revisión detectó además un cierre durante las nuevas consultas de control:
el Launcher podía empezar a aplicar después de solicitar apagar para actualizar.
Se comprueba el cierre tras las esperas y antes de empezar una escritura. Las
regresiones verifican que un `begin` remoto conserva el original y reanuda una
sola vez, y que una confirmación física ya iniciada termina su diario.
`tools.validate_robbery_recovery_package` permite repetir los casos de runtime
con los módulos congelados finales, sin recurrir a fuentes de la aplicación.

## Publicación y límite de la comprobación

PUBLICADO / VERIFICADO el 2026-12-01, fuente `fdec6e3` en
`claude/net-friendship-discord`:

- Launcher estable 0.26.20: 159557327 bytes, SHA-256
  `130d67dce02ee7337a40c9f8f86c44da08a4fe7d54b5deb2a9b336e9974a3a2e`.
  Manifiesto Ed25519 verificado con la clave pública del propio paquete;
  política de distribución privada sin Authenticode ya autorizada. Se subió
  primero el instalador, se releyó entero por HTTPS y se comprobó su SHA-512
  antes de publicar el feed.
- Web Cloudflare `bd27daf5-6dd7-47e6-a90f-997e489be23e`, descarga 0.26.20.
  Rollback de web: `b71d3bed-6bb7-421d-8635-3aad60a3c829`. Para Launcher se
  conserva el instalador/feed 0.26.19; no se fuerzan downgrades.
- API `58095a84` y verificador `79e5308c` sin redesplegar. SQL 001–093,
  sin migraciones nuevas. Ruleta oculta, sin imports ni rutas públicas.

Build externo `%LOCALAPPDATA%/PokeApp-builds/0.26.20-public/`, SDK 9.0.318
verificado contra SHA-512 oficial y parser autónomo .NET 8.0.29. Auditoría
del paquete PASS (334 archivos de runtime). Pruebas sobre bytecode congelado:
27 de recuperación automática PASS; integración nativa del paquete: 21 de
entregas y 17 de corrección de objetos PASS. Arranque Electron con perfil
vacío aislado, IPC real y recuperación de caída del núcleo: nueve checks PASS.
No se instaló un candidato sobre el perfil real del propietario.

Comprobación pública final: 143 checks PASS, 35 GET/HEAD, los 26 recursos web
(JS/CSS, HTML y configuración) coinciden con la compilación, feed y ambas
rutas de descarga corresponden al instalador publicado, API de 148 paths y
permisos intactos. Cero credenciales, inicios/renovaciones de sesión o comandos
de juego en ese validador. Reporte privado:
`data/validation/robbery-auto-recovery-2026-12-01/public-verification.json`.
La primera consulta coincidió con la propagación de dos recursos y devolvió
el fallback SPA anterior; la pasada final comprueba sus bytes nuevos. Se
corrigió además el helper para consultar `index.html` por su ruta canónica `/`,
manteniendo prohibidos los redirects. Se conservan ambas pasadas previas.

La lectura real posterior mantiene la obligación de Samu sin claim/begin ni
resultado. No se fabricó una prueba ni se marcó retirada usando una copia.
Debe instalar 0.26.20 desde `/launcher/download` si 0.26.19 aplaza la actualización,
abrir su partida de Liga y dejar Azahar cerrado: el flujo automático procesará
sus bytes actuales, replanificando si ha jugado desde el origen. Solo el recibo
real de su Launcher y la prueba del servidor podrán cerrar la retirada.
