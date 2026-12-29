# PROGRESO – Hermanos Jiménez · Automatización del archivo cronológico

Archivo vivo para continuar el desarrollo entre sesiones. Actualizar al cerrar cada
sesión.

## Estado por fases

| Fase | Estado | Notas |
|---|---|---|
| 1. Análisis y reglas | **Completada** | Formato 1 y PRUEBA.ods analizados. RECYTRACK desactivado (la empresa no lo usa). |
| 2. Reconocimiento documental | **Avanzada** | Formato 1 por zonas (casillas, sello, ticket, QR) validado con 9 DI reales (3 PDF). Separación de documentos por página. Falta: más muestras de otras plantas y residuos, IA opcional. |
| 3. Base de datos y validaciones | **Hecha** | SQLite local (`store.py`): escaneos, documentos, correcciones, actividad. Duplicados contra la base y contra la hoja. |
| 4. Escritura segura | **Hecha (en copias)** | `.ods` y `.xlsx` (Excel, `xlsx_writer.py`: edición directa del XML de la hoja). Bloqueo, copia, verificación, diario, reversión. El modo real exige prueba supervisada (al menos un lote en la copia) y escribir ACTIVAR. |
| 5. Interfaz | **Hecha** | `gui.py` (PySide6): lista, visor de páginas, 26 columnas con colores y explicación, corregir, confirmar, descartar, registrar, deshacer, actividad, errores, modo prueba/real. |
| 6. Monitorización de escaneos | **Hecha** | `watcher.py`: avisos del sistema + revisión cada 30 s, espera a que el escáner termine, no repite archivos ya leídos. Lectura en segundo plano. Archivado a PROCESADOS solo en modo real. |
| 7. Pruebas completas | Avanzada | 104 pruebas, incluida la pantalla sin monitor y el flujo completo con los 9 DI reales en una copia .xlsx. |
| 8. Instalador y documentación | **Hecho (versión de prueba)** | Flujo de GitHub en Windows: pruebas (99 OK), PyInstaller, Tesseract 5.5 con idiomas fijados por huella, autoprueba del programa empaquetado, Inno Setup. Publicado como versión de prueba `archivo-cronologico-prueba`. Guía: `docs/guia-instalacion-y-uso.md`. Falta: prueba supervisada en la oficina. |

## Bloqueos

1. Más DI de ARECOSUR con otros residuos y clientes para afianzar la lectura.

## Hecho en la sesión 1 (2026-11-25)

- Estructura del proyecto `archivo-cronologico/`, dependencias, `.gitignore` que excluye
  documentos de clientes.
- Esquema exacto de las 26 columnas y comparación estricta de cabeceras.
- Modelo de datos con procedencia/confianza/estado por campo.
- Validadores: NIF/CIF/NIE (dígito de control), NIMA, LER, pesos kg/t con separadores
  españoles, fechas d/m/a, DI, ticket.
- Catálogos LER (cap. 17 y frecuentes) y operaciones R1–R13/D1–D15.
- Definiciones YAML de los formatos 1 y 2 (borrador) y motor genérico de secciones y
  etiquetas; reglas: peso real (F1), peso de aceptación (F2), ticket/tratamiento/
  aceptación nunca inventados.
- Lector local: texto PDF, OCR Tesseract, orientación OSD, inclinación, CLAHE, QR.
- Inspector ODS/XLSX de solo lectura y herramienta de análisis con verificación SHA-256.
- Pruebas: 45 (incluye OCR real sobre escaneos sintéticos girados 180° e inclinados).

## Sesión 2 (2026-12-28)

- La empresa respondió a las 12 preguntas. Incorporado a `config/columnas.yaml`, a los
  formatos y a las reglas: A correlativo; B = número de báscula junto al sello; V en
  kg; C = traslado, W = entrega; F = descripción del DI; K = inscripción de HJ (fija);
  P = «P03/P04»; Q–T vacías; Y = «SI» con sello del vertedero; un peso por DI.
- Nuevo `mapping.py`: construye la fila de 26 columnas con su procedencia.
- 49 pruebas.

## Sesión 2 (cont.) – documento real del formato 1

- Recibido `DI_PRUEBA.pdf` (Ricoh, 1 bit, 200 ppp, sin texto). Guardado en `referencias/` (fuera de Git).
- Nuevos módulos: `template.py` (marco, enderezado, casillas, OCR por zonas sin líneas de tabla),
  `template_extract.py` (lectura por plantilla, sello, ticket, comprobaciones cruzadas),
  `pipeline.py` (páginas → documentos → campos; respaldo por etiquetas).
- QR con zbar (pyzbar) y OpenCV de respaldo. El enlace no se abre nunca.
- Respuestas: K = «A02», Q–T = planta de reciclaje, X = fecha de entrega, «P03/P04» confirmado.
- Formato 1 reescrito con las etiquetas reales y la plantilla calibrada.
- Prueba con documento real: `referencias/<doc>.esperado.json` + `tests/test_documentos_reales.py`.

## Sesión 2 (cont.) – PRUEBA.ods y escritura segura

- Recibido PRUEBA.ods (en `referencias/`, fuera de Git). Cabeceras reales B «NUMERO2», C «FECHA2».
- Mapeo rehecho con los registros reales: G–K operador (constantes), L–P origen, Q–T destino
  desde el maestro de plantas, F por equivalencia LER, D con prefijo «DI», E compacto, mayúsculas.
- `masters.py` + `tools/importar_maestros.py` → `datos/maestros.yaml`.
- `spreadsheet/ods_writer.py`: escritura segura, verificación, diario y reversión.
- `tools/registro_prueba.py`: escaneo → fila → COPIA del cronológico.
- RECYTRACK desactivado (`activo: false`).

## Sesión 3 – Segunda tanda de DI y una sola planta

- Recibido A15477_DI.pdf (3 DI, todos a ARECOSUR). Verificados a mano → `A15477_DI.esperado.json`.
- Ticket bajo el sello + segunda lectura; R5 con segunda lectura; fechas con cifras separadas;
  peso con corrección a mano → contradictorio.
- `config/plantas.yaml` + `plants.py`: solo ARECOSUR activa (petición de la empresa).
- 69 pruebas; 4 DI reales leídos correctamente.

## Sesión 3 (cont.) – Respuestas de la empresa

- A = correlativo asignado al escribir (`next_numero`); D tal como viene (21 o 22 cifras);
  F = descripción del DI; T = «G04/G05» fijo. 71 pruebas.

## Sesión 3 (cont. 2)

- «1,00» en KG REALES = menos de 1 t → peso vacío y en duda para confirmar.
- Notas sueltas de A: borrado verificado (85 en PRUEBA.ods, B–Z idénticas). 74 pruebas.

## Sesión 3 (cont. 3) – DI_A15444.pdf

- 5 DI más (4 ARECOSUR, 1 Reciclados Roster). Marco ajustado por líneas de tabla;
  consenso de lecturas en tratamiento, pesos y fechas. 75 pruebas, 9 DI reales.

## Sesión 3 (cont. 4) – Datos de instalación

- `config/instalacion.yaml` + `settings.py`: C:\ESCANER, HNOS2026 en el escritorio (detección
  del escritorio real de Windows), C:\ESCANER\PROCESADOS, datos en %LOCALAPPDATA%\HJArchivo.
- `archive.py`: mover originales a PROCESADOS\AAAA\MM con verificación SHA-256.
- `tools/comprobar_instalacion.py [--crear]`.

## Sesión 4 (cont.) – Datos guardados

- `memory.py` + tabla `memoria` en SQLite: reglas «cuando en L/M/N aparezca X, poner en
  L/N/O el valor Y». Solo con confirmación (pregunta tras corregir) o a mano. No se rellena
  la dirección (M) desde el nombre: una empresa tiene muchas obras.
- Carpeta de entrada `C:\ESCANER\PROCESADOS` (apuntados en `PROCESADOS\APUNTADOS`).

## Próximos pasos

2. Más escaneos del formato 1 → ampliar `*.esperado.json` y ajustar la plantilla.
3. Fase 3: esquema SQLite, maestro de instalaciones (corrige nombres como «Ecológicas»),
   duplicados por DI + QR + huella del archivo.
4. Fase 5: interfaz (revisión con documento a la izquierda y 26 columnas a la derecha).
5. Fase 6: vigilancia de la carpeta del escáner.

## Entorno de desarrollo

- Python 3.13, Tesseract 5.3 con `spa`, OpenCV 5, PyMuPDF, lxml, openpyxl.
- Ejecutar pruebas: `cd archivo-cronologico && python -m pytest -q`.

## Sesión 4 (2026-12-29) – Programa utilizable

- El archivo de la empresa lo guarda Excel (meta.xml de PRUEBA.ods: MicrosoftExcel), así que
  HNOS2026 será probablemente .xlsx: escritura segura en Excel con las mismas garantías.
  Una celda con solo un espacio (R7822 en la conversión) no cuenta como dato.
- Base de datos SQLite, lógica del programa (`service.py`), vigilante y pantalla.
- Errores encontrados al probar con los PDF reales y corregidos: ajustes parciales que
  perdían valores por defecto; el vigilante volvía a leer cada 30 s los escaneos ya leídos.
- Arranque: `python -m hj_archivo` (o `archivo-cronologico` si se instala el paquete).
- Instalador de Windows (155 MB, sin administrador). Se construye solo al subir cambios
  (`.github/workflows/archivo-cronologico-windows.yml`) o en Windows con
  `packaging\construir.ps1`. Autoprueba: `ArchivoCronologico.exe --autoprueba`.
- Atención: en Windows va Tesseract 5.5.3; la validación con los 9 DI reales se hizo con
  5.3.4 (mismos modelos de idioma). Comparar en la prueba supervisada.

## Sesión 4 (cont.) – Datos guardados

- `memory.py` + tabla `memoria` en SQLite: reglas «cuando en L/M/N aparezca X, poner en
  L/N/O el valor Y». Solo con confirmación (pregunta tras corregir) o a mano. No se rellena
  la dirección (M) desde el nombre: una empresa tiene muchas obras.
- Carpeta de entrada `C:\ESCANER\PROCESADOS` (apuntados en `PROCESADOS\APUNTADOS`).

## Próximos pasos

1. Prueba supervisada en la oficina con DI reales (modo prueba) y revisión de la copia en Excel.
2. Activar el modo real cuando la empresa dé el visto bueno.
3. Habilitar otras plantas (datos Q–S) y afianzar con más muestras.
