# Registro de cambios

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
