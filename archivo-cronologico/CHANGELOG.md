# Registro de cambios

## [0.7.0] – 2026-12-29 – Datos guardados (memoria)

### Añadido
- Al corregir el CIF, el NIMA o el nombre, el programa pregunta si debe recordarlo.
  Con confirmación, la próxima vez lo rellena solo (p. ej. «CARTUJA» → su CIF; dirección
  de la obra → su NIMA) en los DI nuevos y en los que están por revisar.
- Herramientas → Datos guardados: ver, añadir a mano, modificar y borrar; proponer desde
  HNOS2026 clientes con CIF constante y obras con NIMA constante (el usuario elige).
- Si el escaneo dice otra cosa distinta de lo guardado, no se sobrescribe: queda en amarillo.
  Lo corregido a mano en un documento siempre manda. Tolera una letra mal leída (CARTUJ4).

## [0.6.1] – 2026-12-29 – Carpeta de los DI y hojas que no son DI

### Cambiado
- Los DI se cogen solo de `C:\ESCANER\PROCESADOS`; lo de fuera no se toca. Los ya apuntados
  se guardan en `C:\ESCANER\PROCESADOS\APUNTADOS\año\mes`.
- Lo que no es un DI (fotos, DNI…) ya no aparece para revisar: queda en «Escaneos con error»
  y el archivo no se toca.
- Lo leído antes de otra carpeta y sin revisar pasa a «Descartados» (recuperable).
- Las pruebas usan datos ficticios (ningún dato de clientes en el repositorio).

## [0.6.0] – 2026-12-29 – Pantalla de revisión, vigilante y Excel

### Añadido
- Pantalla de revisión (amarillo, negro y blanco): documento a la izquierda, 26 columnas a la derecha.
- Vigilancia de la carpeta del escáner y lectura en segundo plano.
- Base de datos local de escaneos, documentos, correcciones y actividad.
- Escritura segura en archivos de Excel (.xlsx).
- Modo prueba (copia del archivo) y modo real, que solo se puede activar tras la prueba supervisada.
- Instalador de Windows con el lector de texto incluido, autoprueba y guía de instalación y uso.
- Registro de errores, una sola ventana abierta y lectura inicial de los datos de referencia de HNOS2026.

### Corregido
- Ajustes parciales del usuario que borraban valores por defecto.
- El vigilante ya no repite escaneos ya leídos.

## [0.5.1] – 2026-12-29 – Ajustes de instalación

### Añadido
- Ajustes por equipo (carpeta del escáner, archivo cronológico en el escritorio, procesados, datos).
- Archivado verificado de los originales en PROCESADOS\AAAA\MM (nunca se borran).
- Herramienta de comprobación de la instalación.

## [0.5.0] – 2026-12-29 – Marco por líneas de tabla y lecturas por consenso

### Añadido
- Ajuste del marco con la huella de líneas horizontales del formulario.
- Consenso de varias lecturas para tratamiento, pesos y fechas.
- Reciclados Roster como planta conocida (no habilitada).
- Pruebas: «debe_marcarse» exige que lo mal leído quede marcado para revisión.

### Cambiado
- Tratamiento (U) es obligatorio para registrar.
- Limpieza de textos («$.L.», signos iniciales) y aviso de confusiones O/0, I/1.

## [0.4.2] – 2026-12-29 – Peso menor de 1 t y notas de la columna A

### Añadido
- Regla «menos de 1 tonelada»: «1,00» en KG REALES deja el peso en duda para confirmar.
- Borrado verificado de las notas sueltas de la columna A (herramienta y al registrar).

## [0.4.1] – 2026-12-29 – Respuestas de la empresa

### Cambiado
- Columna A: número correlativo asignado al registrar.
- Columna D: DI tal como viene (21 o 22 cifras), sin aviso.
- Columna F: descripción tal como viene en el DI.
- Columna T: siempre «G04/G05».

## [0.4.0] – 2026-12-29 – Una planta habilitada y lectura más fiable

### Añadido
- `config/plantas.yaml`: plantas de destino con activación individual (solo ARECOSUR activa).
- Reconocimiento de la planta por CIF, NIMA, nombre, correo o sello, con detección de contradicciones.
- Segundas lecturas para el ticket de báscula y el código de tratamiento.
- Pruebas con un PDF real de 3 DI.

### Cambiado
- El ticket es el número aislado bajo el sello (se descartan teléfono y CP del sello).
- Fechas con cifras separadas por el OCR; pesos con corrección a mano → contradictorio.

## [0.3.0] – 2026-12-28 – Archivo cronológico real y escritura segura

### Añadido
- Escritura segura en ODS: comprobación de bloqueo, cabeceras y duplicados; archivo temporal,
  verificación celda a celda, copia de seguridad, sustitución atómica, diario de lotes y reversión.
- Importación de maestros (plantas de destino, descripciones LER) desde el archivo cronológico.
- `tools/registro_prueba.py` para pruebas supervisadas sobre copias.

### Cambiado
- Cabeceras reales (B «NUMERO2», C «FECHA2») y mapeo según los registros existentes.
- La siguiente fila libre se calcula sobre B–Z (la columna A tiene notas sueltas).
- RECYTRACK desactivado por defecto.

## [0.2.0] – 2026-12-28 – Formato 1 con documento real

### Añadido
- Lectura por plantilla de zonas: localización del marco del formulario, enderezado exacto,
  OCR por celda sin líneas de tabla, casillas marcadas, sello del vertedero y ticket de báscula.
- `pipeline.py`: separación de documentos por página y respaldo por etiquetas.
- Lectura de QR con zbar; comprobaciones cruzadas (estructura del DI, fechas, sello ↔ destino).
- Pruebas con documentos reales mediante `referencias/*.esperado.json` (fuera de Git).

### Cambiado
- Formato 1 reescrito con las etiquetas reales del documento (estado: validado con 1 muestra).
- Mapeo: K = «A02», Q–T = planta de reciclaje, X = fecha de entrega; L–O pendientes.

## [0.1.1] – 2026-12-28

### Cambiado
- Reglas acordadas con la empresa: NUMERO correlativo, ticket de báscula, cantidad en kg,
  fechas de traslado y entrega, descripción del DI en F, inscripciones fijas en K y P
  («P03/P04»), Q–T vacías y aceptación «SI» cuando aparece el sello del vertedero.

### Añadido
- `mapping.py`: construcción de la fila de 26 columnas con su procedencia por celda.

## [0.1.0] – 2026-11-25 – Fase 1

### Añadido
- Esquema de las 26 columnas de `AGENTE_Y_TRANSPORTISTA` y validación estricta de cabeceras.
- Validadores de NIF/CIF/NIE, NIMA, LER, pesos (kg/t), fechas, DI y ticket.
- Definiciones de formato en YAML (Carta de Porte HJ y RECYTRACK, en borrador) y motor de extracción.
- Lectura local de PDF y OCR (Tesseract) con corrección de orientación e inclinación y lectura de QR.
- Inspector de solo lectura de ODS/XLSX y herramienta `tools/analizar_referencias.py`.
- 45 pruebas automatizadas.
