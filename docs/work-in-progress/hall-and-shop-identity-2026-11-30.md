# Hall compacto y compras con el objeto correcto

Estado: publicación autorizada por el propietario el 2026-11-30 («subelo»),
en preparación. Implementación y validación local terminadas; 091 todavía no
aplicada. La partida local de Iker sigue pendiente de localizar y sustituir.

## Hall

El propietario pide reducir las imágenes de Leyendas sin hacerlas pequeñas.
Retratos de 300 a 228 px; sprites de hasta 144 a 108 px; filas de equipo de
160 a 120 px. Tarjetas, encabezados y móvil ajustados proporcionalmente.
El ancho máximo del Hall pasa de 1800 a 1600 px.

Verificado con 7 pruebas unitarias, Playwright en 2560/1440/1280/390 px,
compilación de producción y revisión visual de las capturas en
`docs/evidence/hall-balanced-2026-11-30/`.

## Compras

El catálogo anterior identificaba tres objetos por el nombre de otro. Tanto
el contrato Python como el parser nativo coincidían en el objeto equivocado.
Se corrigen conjuntamente identificador, nombre, efecto e imagen:

| Compra | Antes entregaba | Ahora entrega |
|---|---|---|
| Lupa | Telescopio, 276 | Lupa, 265 |
| Baya Ziuela | Baya Atania, 150 | Baya Ziuela, 157 |
| Baya Atania | Baya Caquic, 156 | Baya Atania, 150 |

La Lupa aumenta la precisión un 10%; Ziuela cura los problemas de estado y
la confusión; Atania cura el sueño. Se mantienen los códigos nativos anteriores
para recuperar operaciones históricas. Las nuevas reservas de estas compras
rechazan los objetos anteriores. No se reescriben compras ni recibos históricos.

La auditoría contrasta las 126 identidades nativas con los recursos inglés y
español de PKHeX.Core 24.11.11, y los 50 productos directos con su objeto e
imagen local. No se detectaron más cruces. Las familias de elección conservan
sus opciones y las restricciones por juego.

091 actualiza únicamente imágenes/descripciones de los tres artículos. El
bootstrap se regenera incluyendo también la 090 ya existente. Para publicar
el arreglo completo se necesitan migración 091, API, web y Launcher con el
parser nuevo; cambiar solo la web no corrige la entrega en el juego.

Validación: 88 pruebas Python de contrato/API/entrega/auditoría/esquema,
68 de reparación/compras/canje/lecturas, 45 de web, 83 comprobaciones del
Launcher Electron y 2104 comprobaciones nativas en X/Y/OR/AS/SN/MN/US/UM.
El parser compila sin errores ni advertencias; la matriz nativa no rechazó
ninguna de las firmas de Gen7. Evidencia nativa privada:
`data/validation/shop-identity-2026-11-30/shop-item-checks.json`.

## Copia corregida de Iker

Lectura remota confirmada: la compra de Lupa terminó entregando Telescopio en
Pokémon Y el 2026-11-29, a las 23:25 de Madrid. La última partida sincronizada
coincide exactamente con el resultado de esa entrega.

Se descargaron por lectura las copias anteriores y posteriores y se verificaron
sus SHA-256. `tools/repair_lupa_delivery.py` exige que la entrega histórica se
pueda reproducir byte a byte; después prepara, desde el mismo origen, la
entrega de Lupa usando el escritor nativo y su verificación independiente.
Solo crea un archivo nuevo; nunca reemplaza una partida ni modifica el servidor.

Artefactos privados, excluidos de Git:

- `data/repairs/iker-lupa-2026-11-30/Iker-Pokemon-Y-Lupa.sav`
- `data/repairs/iker-lupa-2026-11-30/Iker-Pokemon-Y-Lupa.sav.repair.json`
- Copias de origen, resultado anterior y recibo original en el mismo directorio.

Resultado: Telescopio 1 → 0; Lupa 0 → 1. Comparación independiente de la
lectura completa: Pokémon, entrenador y progreso idénticos. El inventario
solo cambia esos dos objetos y el archivo cambia tres bytes.

SHA-256 de la partida anterior:
`f68fbf454a413db7b7c3bd80995cf0064a49ca1c2b7a513a380c33c3dfd16f6d`.
SHA-256 corregido:
`a453f9c60f2c8cddf17b319847dbc6a6664bd42f84c6343bfa0a873254fb75f2`.

Pendiente: aplicar la copia en el ordenador de Iker. Antes debe comprobarse que
su archivo actual sigue teniendo el hash anterior; una copia local más reciente
necesita corregirse sobre su propio estado para conservar el progreso. Se ha
preguntado al propietario dónde está la partida actual. La copia remota por sí
sola no prueba que Iker no haya seguido jugando. No registrar esta reparación
como aplicada hasta comprobar la sustitución y su posterior sincronización.
