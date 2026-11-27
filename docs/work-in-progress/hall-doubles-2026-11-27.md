# Hall de la Fama: Copa de dobles, retrato y formas

Actualización de tamaño solicitada el mismo día: tarjetas, retratos y Pokémon
más grandes, con scroll vertical. El mínimo de tarjeta de 360 px evita las
columnas vacías que estrechaban las tarjetas en 2560 px; el Hall aprovecha hasta
1800 px de ancho. Los títulos bajan de fila cuando hace falta espacio.
Apartados, títulos y equipos completos se conservan. Verificación de diseño y
cuatro Playwright correctos en 2560/1440/1280/390, build y formato correctos.
Capturas: `docs/evidence/hall-scale-2026-11-27/`.
Verificación posterior con la web/API reales: correcta en 2560/1440/390 px,
sin desbordamiento horizontal y con scroll vertical. A 2560 px las tarjetas
miden 461 px, los retratos 300 px de alto y los sprites unos 134 px de ancho.
Los tres apartados mantienen sus títulos y las dos Copas Dobles sus seis Pokémon.

Estado actual publicado: web `0a52ac8e-99c8-473f-b61b-5f9c697cd7a3`, código
`c55b11d` en `claude/net-friendship-discord`. Rollback a la presentación anterior:
`ecaca8d9-221d-4ca8-9dda-a716fd79febd`.

Actualización del mismo día, por preferencia posterior del propietario: cada
entrenador tiene su propio apartado. La Copa Dobles suma un título tanto a
Miguel (3 en total) como a Aaron (1 en total), y en ambos apartados muestra el
equipo completo: Salamence, Gengar, Rotom, Deoxys, Ampharos y Togekiss. La tarjeta
indica el compañero. No queda una tarjeta conjunta aparte. Los títulos comparten
la misma definición del equipo, para conservar los seis Pokémon en ambos.

Comprobaciones de esta reorganización: 7 pruebas unitarias del Hall, 3 pruebas
Playwright (1440/1280/390), compilación de producción y formato correctos.
Capturas revisadas: `docs/evidence/hall-individual-doubles-2026-11-27/`.
Verificación pública con la sesión existente y API real de solo lectura: PASS
en 1440 y 390 px, tres apartados, siete tarjetas y 42 sprites. Las dos Copas
Dobles cargan los seis Pokémon y el retrato de cada campeón; contadores y
trofeos de Miguel/Aaron correctos, sin desbordamiento ni errores. Capturas
`public-hall-{miguel,aaron}-{1440,390}.png`. Ninguna escritura de negocio.

## Publicación inicial

Publicado el 2026-11-27 por petición del propietario («publicalo»).

- Web: `https://pokeapp-web.pokeapp-v2.workers.dev`.
- Versión Cloudflare: `b50b2499-c5e4-4c14-8129-ef0bd3299737`.
- Versión anterior para rollback: `09ef2e39-2554-4907-8b12-8704953e2d7e`.
- Código: `c08afae`, subido a `claude/net-friendship-discord`.
- Solo frontend y activos; publicación mediante `npm run deploy` del build de producción verificado.

La tarjeta conjunta «Copa de dobles» aparece debajo de las Leyendas individuales,
con el mismo estilo y los dos retratos. El propietario confirmó los equipos:
Aaron con Gengar, Ampharos y Togekiss; Miguel con Rotom, Deoxys y Salamence.
No indicó el juego de la copa. Los Pokémon mantienen las animaciones existentes.

El retrato de Aaron es el adjunto del propietario, conservado en
`assets/trainers/AARON.png` y reducido por el pipeline habitual a 267 × 400 para
la web. La URL lleva `?v=0ff64a85` para renovar la caché.

Cuando una forma no tiene imagen, `PokemonSprite` usa la especie base. Si un
activo falla, intenta el arte local alternativo antes de mostrar un error.
Esto cubre los colores de Florges y otras formas sin imagen propia; las formas
que ya tienen arte verificado se conservan.

Verificación previa: 419 pruebas unitarias, 7 pruebas Playwright locales,
compilación de producción y formato correctos. Capturas revisadas en 1440,
1280 y 390 px: `docs/evidence/hall-doubles-2026-11-27/`.

Verificación pública: HTTP 200 y SHA-256 idéntico al build local para el HTML,
configuración, JS principal, CSS, módulo del Hall, retrato de Aaron y Florges
Gen7. Navegación directa a `/hall` y feed estable del Launcher accesibles.

Comprobación posterior en Edge contra la web y API reales: sesión existente
del Launcher, sin renovar ni modificar sus credenciales, y solo lecturas de API.
`/v1/me`, temporadas, entrenadores, resumen de avisos y Hall devolvieron 200.
La tarjeta conjunta cargó sus dos retratos y seis Pokémon en 1440 y 390 px,
sin desbordamiento ni errores; 36 sprites en todo el Hall. No se interceptaron
respuestas de API ni se realizaron escrituras de negocio. Capturas públicas:
`public-hall-doubles-1440.png` y `public-hall-doubles-390.png` en la carpeta
de evidencia. Cloudflare confirma la versión nueva al 100 %.
