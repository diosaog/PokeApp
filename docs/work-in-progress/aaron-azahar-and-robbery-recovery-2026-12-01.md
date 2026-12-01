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

## Samu — código validado, publicación pendiente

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
