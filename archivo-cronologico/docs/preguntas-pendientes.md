# Decisiones con Hermanos Jiménez

## Respuestas recibidas (2026-12-28)

| # | Tema | Respuesta de la empresa | Cómo queda en la aplicación |
|---|---|---|---|
| 1 | A – NUMERO | Correlativo para llevar la cuenta. | La aplicación asigna el último NUMERO + 1 al registrar cada documento. |
| 2 | B – NUMERO TICKET | Número de la báscula del vertedero, abajo junto al sello. | Se lee de la zona del sello (fase 2). Si no aparece, queda pendiente. |
| 3 | V – unidad | Kilogramos. | V se escribe en kg. |
| 4 | Fechas | Arriba a la derecha va la fecha de traslado; abajo, la de entrega. En X va la fecha de entrega de abajo a la derecha. | C = fecha de traslado; W y X = fecha de entrega. |
| 5 | F – descripción | La misma descripción que trae el DI (p. ej. «mixto asfáltico LER 170107»). | F copia la descripción del DI tal cual; no se usa el catálogo LER. |
| 6 | Inscripciones | El primer Nº de inscripción es el de Hermanos Jiménez (**A02**); el segundo, el de la planta: «P03/P04» en todos. | K = «A02»; P = «P03/P04» (fijos). |
| 7 | Bloques G–T | El productor es el origen del traslado. El transportista no se registra. Q–T son los datos de la planta de reciclaje. | G–J = origen del traslado; Q–T = planta de destino (nombre, CIF, NIMA, inscripción). |
| 8 | Y – aceptación | SÍ cuando aparece el sello del vertedero. | Regla aprobada: sello detectado → «SI». Sin sello → pendiente. |
| 9 | U – tratamiento | Aparece en los DI. | Se lee del DI; si falta, queda pendiente. |
| 10 | Destino (formato 1) | El destino es el que va marcado con X en el DI. | Se detectará la casilla marcada (fase 2). |
| 11 | Varios residuos | Cada DI tiene un solo peso. | Una fila por DI; un DI repetido se trata como duplicado. |
| 12 | Tipo de archivo | No lo sabe. | Se trabaja con el .ods (PRUEBA.ods). |

## Segunda tanda de respuestas (2026-12-28)

| Pregunta | Respuesta |
|---|---|
| Nº de inscripción de Hermanos Jiménez (K) | A02 |
| Fecha de la columna X | La fecha de entrega de abajo a la derecha |
| Columnas Q–T | Datos de la planta de reciclaje |
| ¿«P03/P04» exactamente así? | Sí |

## Lo que muestra PRUEBA.ods (2026-12-28)

El archivo real resuelve dudas anteriores (la fila 4 agrupa las columnas):

| Columnas | Bloque | Contenido en los registros existentes |
|---|---|---|
| A | NUMERO | Vacía en los registros (hay notas sueltas más abajo: «TIENE 3», «AGO»…) |
| B «NUMERO2» | Ticket | Número (234981) |
| C «FECHA2» | Fecha | Fecha (traslado) |
| D | DI | «DI» + 22 cifras |
| E–F | RESIDUOS | LER como número (170904) y descripción propia de la empresa |
| G–K | OPERADOR | Siempre CUBAS HERMANOS JIMENEZ · C/SERRANO FERNANDEZ Nº10 · B92579093 · 2990000460 · A02 |
| L–P | ORIGEN | Productor: nombre, dirección, NIF, NIMA (vacío), «P03/P04» |
| Q–T | DESTINO | Planta: nombre corto (ARECOSUR), NIF, NIMA, «G04/G05» |
| U | Tratamiento | R5 o vacío |
| V–Y | ACEPTACIÓN | kg (número), fecha de entrega, fecha de aceptación (= entrega), «SI» |

Por tanto: W = X = fecha de entrega (confirmado por los datos); L–O = productor.

## Una sola planta para empezar (2026-12-29)

La empresa empieza con **una planta: ARECOSUR** (Áridos Ecológicos del Sur). Está en
`config/plantas.yaml` como activa; Limpieza de Málaga y Demoliciones FT están preparadas
pero desactivadas. Un DI de una planta no activada se detiene con el aviso «planta aún no
habilitada».

## Respuestas del 2026-12-29

| Tema | Respuesta | Cómo queda |
|---|---|---|
| Columna A | Numeración para ir contando | Se asigna al registrar: continúa desde el mayor número de A o, si no hay, desde el nº de registros (con las 2 filas actuales empieza en 3) |
| DI de 21 cifras | Es antiguo; los nuevos son más largos (22) | D = «DI» + el número tal como viene, de 21 o 22 cifras, sin aviso |
| Columna F | Tal como viene en el DI | F = descripción del residuo leída del DI (en mayúsculas) |
| Columna T | Siempre «G04/G05» | Valor fijo |

## Respuestas del 2026-12-29 (2)

| Tema | Respuesta | Cómo queda |
|---|---|---|
| «1,00» en KG REALES (a veces con un número a mano) | Son menos de 1 tonelada; la planta lo pone así | Regla `peso_menor_1t`: el peso queda vacío y en duda hasta que la empresa confirme el peso exacto. Nunca se escribe 1 kg ni se adivina lo manuscrito |
| Notas sueltas de la columna A | Son observaciones antiguas: ignorarlas y borrarlas | `tools/borrar_notas_columna_a.py` las borra todas (con copia y diario del texto borrado); al registrar, una nota en A se sustituye por el número |

## Instalación (respuestas del 2026-12-29)

| Tema | Respuesta | Cómo queda (`config/instalacion.yaml`) |
|---|---|---|
| Carpeta del escáner | `C:\ESCANER` | Se vigila solo esa carpeta (no sus subcarpetas) |
| Archivo cronológico | En el escritorio, «HNOS2026» | Se busca HNOS2026.ods / .xlsx en el escritorio (también si está en OneDrive) |
| DI procesados | Crear una carpeta | `C:\ESCANER\PROCESADOS\AAAA\MM`; los PDF se mueven tras verificar la copia, nunca se borran |
| Windows | Sin activar | No afecta al programa; se prepara para Windows 10 y 11 |
| Usuarios | Solo una persona | Sin usuarios ni contraseñas en el programa |

## Lo que aún falta confirmar

| # | Pregunta |
|---|---|
| 0 | ¿HNOS2026 termina en .ods (LibreOffice) o en .xlsx (Excel)? La escritura segura está hecha para .ods. |
| 1 | Demoliciones FT, Limpieza de Málaga y Reciclados Roster: cuándo se habilitan y cómo se apunta cada una en Q–S. |
