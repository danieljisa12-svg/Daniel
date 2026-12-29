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

## Lo que aún falta confirmar

| # | Pregunta |
|---|---|
| A | Columna A (NUMERO): está vacía en los dos registros. ¿Se deja vacía o se numera? ¿Desde qué número? |
| B | El DI impreso tiene 21 cifras (299000046020260015615) y los del archivo «DI» + 22. ¿Cómo se apunta? |
| C | Columna F: el archivo usa una descripción propia por código (200307 → VOLUMINOSO), no la del DI. ¿Se usa la ya registrada para ese código y, si el código es nuevo, la del DI? |
| D | Columna T: «G04/G05» en las dos plantas. ¿Es igual para todas las plantas? |
| F | DI 14696 (16/10/2026): en KG REALES pone «1,00» impreso y «-400» a mano. ¿Cuál es el peso real: 400 kg? ¿Es habitual corregir a mano? (El programa no lo decide: lo deja para revisar.) |
| G | Demoliciones FT: cuando se habilite, ¿cómo se apunta en Q–T? |
| E | Columna A, filas 2294–5349: hay notas sueltas de otros años. ¿Se pueden borrar? Al llegar a esa fila el programa se detiene para no sobrescribirlas. |
