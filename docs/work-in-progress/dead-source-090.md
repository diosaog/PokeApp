# Lectura del historial de muertos: 090

Petición del propietario, 2026-11-27: Anto y STeeLAG aparecían con puntos pendientes
y la J2 no se podía abrir, pese a seguir usando sus partidas normales.

La lectura nativa y los envíos eran correctos: cajas completas, hashes y
propietarios coincidentes y revisiones actuales aceptadas. La validación del
historial rechazaba cualquier Pokémon ambiguo del save, aunque estuviera vivo y
fuera de la caja de muertos. Los casos afectados eran dos Pokémon de otro
entrenador original en Caja 1 de Anto y uno en el equipo de STeeLAG, todos sin
candidatos ni colisiones. La caja de muertos conservaba sus dos/siete ocupantes
en todas las revisiones desde el último seguimiento válido.

090 permite esa ambigüedad ajena al historial y conserva las comprobaciones de
propietario, hash, revisión, caja completa, evidencia exacta, candidatos y
colisiones de identidad. No asigna identidades nuevas ni autoriza operaciones
sobre los Pokémon ambiguos.

También corrige el bloqueo persistente del seguimiento. La recuperación solo
limpia el motivo del bloqueo y avanza su marcador de revisión si demuestra una
cadena continua con idénticas tuplas de muertos y sin cambios de ciclo. El
prefijo anterior al marcador se valida con el criterio antiguo para no ocultar
eventos que un seguimiento anterior pudiera haber omitido. Si no se puede
demostrar, conserva el bloqueo y el marcador.

Pruebas: 111 unitarias de API/Liga/identidad/release, 26 comprobaciones SQL y
reproducción del fallo en 089. Ensayo sobre la copia real: exactamente dos
historiales recuperados, cambios limitados a cuatro campos de seguimiento;
109 tablas existentes, 116 lecturas normalizadas y permisos sin cambios
inesperados. El esquema actualizado coincide con un 001–090 limpio.

Copia privada: `%LOCALAPPDATA%/PokeApp-migration-evidence/dead-source-090/`.
Archivo `pre-release-20261127T154403Z.dump`, SHA-256
`a99509036876edc5552c7b8c4b1cba32aba519d3e5cb376d4ec1ec48f0808562`.
La evidencia pública del ensayo está en `docs/evidence/dead-source-090/`.

La publicación modifica únicamente funciones SQL y el estado derivado de
seguimiento demostrado; no necesita actualizar API, web ni Launcher. No cambia
archivos de partida, contadores confirmados, eventos, monedas ni snapshots.
