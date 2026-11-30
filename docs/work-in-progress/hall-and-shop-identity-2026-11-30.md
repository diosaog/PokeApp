# Hall compacto y compras con el objeto correcto

Seguimiento autorizado por el propietario: corregir directamente la partida
que ya tiene la aplicación y propagar automáticamente la sustitución al
Launcher. No pedir a Iker ni al propietario que envíen un archivo. La copia
de la aplicación YA está corregida y releída: `f68fbf45…` → `a453f9c6…`.
092, la API automática, la web y Launcher 0.26.19 están publicados y verificados.
La aplicación local de Iker se confirmará con el recibo de su Launcher.

El cambio automático usa la compra original y una única corrección, sin cobrar
otra compra ni reescribir recibos históricos. Conserva los originales, verifica
el cambio de 1 Telescopio a 1 Lupa y el resto de bytes, y registra la copia
corregida mediante la ingestión habitual. El Launcher sustituye el objeto en
la partida seleccionada solo cuando coinciden juego/entrenador, el origen está
sincronizado y el emulador está cerrado. Si la partida ha avanzado, usa sus
bytes actuales; no descarga una copia antigua encima. Journal y recibos
permiten terminar una interrupción sin repetir la sustitución.

Estado: PUBLICADO / VERIFICADO el 2026-11-30, con autorización del propietario
(«subelo»), ampliada a la corrección automática en su siguiente mensaje.
La copia sincronizada de Iker está corregida. Su sustitución local queda
programada automáticamente; no requiere localizar ni enviar archivos.

## Publicación

Código inicial `66cde90a7d135a7c7f000023a512b2b3231798e9`, seguimiento automático
`97d333f11d241d9c3438431588a1a6416f333513`, subidos a
`claude/net-friendship-discord`. Solo se incluyeron los archivos de este arreglo;
los documentos y otros archivos ajenos que estaban sin seguimiento se conservaron.

| Pieza | Publicado | Versión anterior |
|---|---|---|
| API Railway | `76edbc31-e609-467b-90ac-642ac08c5079`, SUCCESS | `ba6564fc-67c4-457d-b62c-ca9dbb9801ce` |
| Web Cloudflare | `08bff8ff-acbb-45df-bb06-b2c836cb8e55`, 100% | `0a52ac8e-99c8-473f-b61b-5f9c697cd7a3` |
| Launcher estable | 0.26.18, firma Ed25519 válida, mínimo 0.26.0 | 0.26.17 |
| Catálogo SQL | 091, `20261130222409`, una sola aplicación | 090 |

Seguimiento automático: API `9b8ad621-30e0-475f-a5f8-ad7b72082e4f` SUCCESS,
web `92114175-25b5-476c-ac6d-7e2b67f67480` al 100%, Launcher 0.26.19 en el feed
estable y SQL 092 `20261130224652` aplicado una vez. Rollback de este seguimiento:
API `76edbc31`, web `08bff8ff` y feed 0.26.18; la partida corregida se conserva.
Nueva tabla/RPC solo de servidor,
RLS forzado; 109 tablas existentes intactas antes de la corrección de Iker.
Ensayo 18/18 y 25 pruebas de esquema/publicación correctos. Cuatro nuevos INFO
del Advisor: RLS privado sin política de navegador, dos índices FK y un índice
nuevo sin uso; sin nuevos WARN/ERROR. Herramientas cerradas sin SQL pendiente.

Validación automática: 117 pruebas Python de servidor/Launcher/lecturas/esquema,
678 comprobaciones nativas en ocho juegos, siete pruebas de frontera Python;
paquete final con 17 comprobaciones de corrección y 21 de entrega anterior.
Incluye emulador abierto, bolsa llena reutilizando el hueco, entrenador distinto,
progreso más reciente, fallos antes de escribir, interrupción tras escribir,
respuesta perdida y reanudación después de iniciar sesión otra vez.
Los originales necesarios para probar el cambio sobreviven a la retención diaria.

El paquete incluye todas las fuentes del adaptador nativo que compila, incluida
la corrección, dentro del archivo de fuentes correspondiente. Launcher 0.26.19:
159.552.012 bytes; SHA-256
`921546ce6d51823af47c20d5b5a45651a992dddcfb7fcc9d2f05b8619d995146`.
Build privado de publicación: `%LOCALAPPDATA%/PokeApp-builds/0.26.19-public-final/`.
Instalador releído íntegramente por HTTPS antes de publicar el feed, SHA-512
y firma Ed25519 válidos. Verificación pública final: 44 comprobaciones PASS,
incluida la API nueva con listado privado por propietario, los activos exactos,
la descarga 0.26.19 y el Hall en 1913/390 px. Solo lecturas de API con la sesión
vigente del Launcher; ningún refresco ni operación de juego de prueba.
Reporte: `data/validation/automatic-item-correction-published-2026-11-30/`.

La API se exportó desde el commit a una carpeta nueva: 359 archivos permitidos,
con manifiesto de hashes. Nunca se subió el directorio de trabajo completo.
La imagen Linux superó sus comprobaciones de parser/progreso en ocho juegos y
los 24 casos de entrenamiento virtual. El verificador no necesitó publicación.

El Launcher se construyó fuera del repositorio. Auditoría del paquete: 334 archivos
de runtime; 21 comprobaciones de entrega del paquete final, y comprobación adicional
de los IDs 265/157/150, correctas. Instalador de 159.508.797 bytes, SHA-256
`16098cfb32df20efff8cc4a4fe071a71d22ac8ec19c6b65b9ce9bcf1483e4b5e`.
Se publicó primero el instalador, se descargó por la ruta pública y se comprobó su
SHA-512 completo; después se publicó el manifiesto firmado y finalmente la web.
Evidencia privada en `%LOCALAPPDATA%/PokeApp-builds/0.26.18-public/`.

091 se ensayó sobre un respaldo fresco de producción (131 tablas restauradas,
18/18 comprobaciones). Después de aplicarla: solo cambiaron las tres filas
previstas de `shop_items`; las otras 108 tablas verificadas, el esquema y los
permisos permanecen idénticos. Sin diferencias nuevas del Advisor. Historial con
83 registros, último 091; herramientas de publicación cerradas, sin pendientes.
Evidencia privada en `%LOCALAPPDATA%/PokeApp-migration-evidence/shop-identity-091/`.

Verificación pública final: 42 comprobaciones PASS. HTML, CSS, JS y sprites
coinciden con el build. La API real ofrece Lupa 265, Ziuela 157 y Atania 150.
Se reutilizó el acceso vigente del Launcher mediante su puente de sesión, sin
renovarlo ni simular respuestas de API. Todas las lecturas reales devolvieron 200.
Hall comprobado en 1913 y 390 px: siete tarjetas, 42 sprites, sin desbordamiento
horizontal ni errores JavaScript; retratos de 228 px y sprites de hasta 108 px en
escritorio, sprites de 88 px en móvil. No se realizaron compras ni cambios de
partidas durante la verificación. Capturas y reporte privado en
`data/validation/hall-shop-published-2026-11-30/`.

Las versiones anteriores se conservan para recuperación. No restaurar la API
antigua como solución al incidente: volvería a ofrecer los tres objetos erróneos.
El catálogo se corrige hacia delante, sin reescribir los recibos históricos.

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

091 actualizó únicamente imágenes/descripciones de los tres artículos. El
bootstrap se regeneró incluyendo también la 090 ya existente. La publicación
completa incluyó migración 091, API, web y Launcher con el parser nuevo;
cambiar solo la web no habría corregido la entrega en el juego.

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

Corrección directa efectuada por `tools/queue_item_correction.py`, con la
autorización del propietario. Nueva partida actual de Liga:
`dac98ce2-1787-5428-9f5c-70e209ad711b`, SHA-256 `a453f9c6…`. La copia personal
también apunta al hash corregido. La lectura del inventario muestra Lupa y la
compra sigue usada. Compras, recibo histórico, monedas, Team Locks, eventos y
totales de muertes no cambiaron; Pokémon, entrenador y progreso idénticos.
El archivo original conserva su hash y sigue disponible en Storage.

Corrección `ed625800-b6a1-5b11-8d5d-42fb058cc69b`, estado PENDING para el Launcher
real de Iker, con copia cloud ya aplicada. No marcarla COMPLETED usando un
fixture ni una copia de validación: solo su Launcher, autenticado como él,
confirmará la sustitución física con prueba nativa de origen/resultado. Al abrir
Launcher 0.26.19 con la partida de Liga seleccionada y el emulador cerrado,
se aplicará automáticamente. Si sus bytes han avanzado, primero se sincronizan
y la sustitución se hace sobre esos bytes; nunca se restaura encima el archivo
antiguo. Las instrucciones anteriores de envío/reemplazo manual quedan anuladas.

Evidencia privada de la corrección efectiva:
`data/repairs/iker-automatic-lupa-2026-11-30/{plan.json,result.json,original.sav,corrected.sav}`.
