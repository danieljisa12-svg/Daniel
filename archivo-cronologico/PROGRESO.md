# PROGRESO – Hermanos Jiménez · Automatización del archivo cronológico

Archivo vivo para continuar el desarrollo entre sesiones. Actualizar al cerrar cada
sesión.

## Estado por fases

| Fase | Estado | Notas |
|---|---|---|
| 1. Análisis y reglas | **Completada** salvo PRUEBA.ods | Formato 1 analizado con un documento real; falta el .ods y un RECYTRACK. |
| 2. Reconocimiento documental | **Avanzada** | Formato 1 por zonas (casillas, sello, ticket, QR) validado con 1 documento real. Separación de documentos por página. Falta: RECYTRACK real, más muestras, IA opcional. |
| 3. Base de datos y validaciones | Validaciones hechas | Falta SQLite y maestros. |
| 4. Escritura segura | Pendiente | Solo existe el inspector de solo lectura. |
| 5. Interfaz | Pendiente | |
| 6. Monitorización de escaneos | Pendiente | |
| 7. Pruebas completas | Pendiente | 50 pruebas (incluye 1 con documento real). |
| 8. Instalador y documentación | Pendiente | |

## Bloqueos

1. **PRUEBA.ods no recibido** (estructura real, registros existentes, siguiente fila).
2. **Ningún documento RECYTRACK real** todavía.
3. Preguntas abiertas en `docs/preguntas-pendientes.md`: qué va en L–O y si W = X.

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

## Próximos pasos

1. Con PRUEBA.ods: verificar cabeceras, tipos de celda, siguiente fila y patrón de NUMERO.
2. Con más escaneos del formato 1 y uno de RECYTRACK: ampliar `*.esperado.json` y ajustar.
3. Fase 3: esquema SQLite, maestro de instalaciones (corrige nombres como «Ecológicas»),
   duplicados por DI + QR + huella del archivo.
4. Fase 4: escritura segura en el .ods (cuidado: Decimal.normalize() da «3.32E+3»; usar
   formato fijo al escribir números).

## Entorno de desarrollo

- Python 3.13, Tesseract 5.3 con `spa`, OpenCV 5, PyMuPDF, lxml, openpyxl.
- Ejecutar pruebas: `cd archivo-cronologico && python -m pytest -q`.
