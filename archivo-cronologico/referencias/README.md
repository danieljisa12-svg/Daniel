# Archivos de referencia

Coloque aquí **copias** de los archivos de referencia (PRUEBA.ods, fotografías y PDF de
los documentos). Esta carpeta está excluida de Git para no publicar datos de clientes.

Después ejecute:

    python tools/analizar_referencias.py referencias/ --salida informes/

La herramienta solo lee los archivos: comprueba la huella SHA-256 antes y después del
análisis y aborta si algún original hubiera cambiado.

## Valores verificados (pruebas con documentos reales)

Para cada documento puede crearse `<nombre>.esperado.json` con los valores
comprobados a mano (ver `DI_PRUEBA.esperado.json`). `tests/test_documentos_reales.py`
procesa el documento y compara campo a campo. Así cada documento nuevo que se
verifique se convierte en una prueba automática sin subir datos de clientes a Git.
