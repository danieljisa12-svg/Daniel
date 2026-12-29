# Archivo Cronológico – Guía de instalación y uso

Para Hermanos Jiménez 2004 S.L. Programa para apuntar los DI escaneados en el archivo
cronológico (HNOS2026) sin teclearlos.

## 1. Instalar

1. Abra el archivo **Instalar_ArchivoCronologico_X.exe**.
2. Windows puede mostrar «Windows protegió su PC» (el programa no está firmado por una
   empresa certificadora). Pulse **Más información** → **Ejecutar de todas formas**.
3. Siga los pasos. Deje marcadas las dos casillas:
   - *Crear un acceso directo en el escritorio*.
   - *Abrir el programa al encender el ordenador* (así vigila la carpeta C:\ESCANER\PROCESADOS).
4. No hace falta ser administrador ni instalar nada más: el lector de texto va incluido.

El programa busca solo:

| Qué | Dónde |
|---|---|
| DI escaneados (solo esta carpeta; lo de fuera no se toca) | `C:\ESCANER\PROCESADOS` |
| Archivo cronológico | `HNOS2026` en el escritorio (.xlsx o .ods) |
| Escaneos ya apuntados | `C:\ESCANER\PROCESADOS\APUNTADOS\año\mes` (se crea sola) |
| Base de datos, copias de seguridad y registro | `%LOCALAPPDATA%\HJArchivo` |

La primera vez lee HNOS2026 (sin modificarlo) para aprender las plantas y descripciones
que ya tiene apuntadas.

## 2. Uso diario

1. Escanee los DI con la Ricoh y póngalos en `C:\ESCANER\PROCESADOS`. Puede escanear varios DI en un
   mismo PDF. Lo que no sea un DI (fotos, DNI…) no se apunta: aparece en
   **Herramientas → Escaneos con error** y el archivo no se toca.
2. El programa los lee solo (unos 15 segundos por DI). Abajo indica lo que está leyendo.
3. Haga clic en cada DI de la lista. A la izquierda ve el escaneo; a la derecha las 26
   columnas:
   - **Blanco**: correcto.
   - **Amarillo**: dudoso, compruébelo con el escaneo.
   - **Gris**: falta el dato.
   - **Rojo**: contradictorio (por ejemplo, un DI que ya está apuntado).

   Pase el ratón por encima de un dato para ver de dónde sale. **Doble clic** para corregirlo.
4. Cuando esté todo bien, pulse **Confirmar** (o Ctrl+Intro). Si falta algo, el programa
   le dice qué.
5. Cierre HNOS2026 en Excel y pulse **Registrar confirmados**. Le enseña la lista y le pide
   confirmación. Antes de escribir hace una copia de seguridad y después comprueba celda
   a celda lo escrito.
6. Si se ha equivocado: **Deshacer último lote** quita esas filas.

**Descartar** sirve para hojas que no son DI o que no se deben apuntar (se pueden recuperar).

## 3. Datos guardados (el programa recuerda)

Cuando corrige el CIF, el NIMA o el nombre de un cliente, el programa pregunta
**«¿Recordar este dato?»**. Puede acortar el texto a buscar (por ejemplo dejar solo
«CARTUJA»). Si pulsa **Recordar**, desde entonces cada DI en el que aparezca ese nombre
llevará ese CIF puesto, y lo mismo con el NIMA de una obra por su dirección. Se aplica
también a los DI que estén esperando revisión.

- Si el escaneo dice otra cosa distinta de lo guardado, no se cambia: sale en amarillo.
- **Herramientas → Datos guardados**: ver todo lo recordado, añadir datos a mano,
  modificarlos o borrarlos. **Proponer desde HNOS2026** le enseña los clientes que en su
  archivo llevan siempre el mismo CIF y las obras con siempre el mismo NIMA, y usted marca
  cuáles guardar.

## 4. Modo prueba y modo real

El programa empieza en **MODO PRUEBA** (franja amarilla arriba): escribe en una copia,
`%LOCALAPPDATA%\HJArchivo\pruebas\HNOS2026_PRUEBA.xlsx`, y no mueve los escaneos.
Su archivo HNOS2026 no se toca.

**Prueba supervisada**: registre varios DI en modo prueba, abra la copia con Excel y
compruebe que las filas están bien (columnas, fechas, números, colores y filtros).

Cuando esté conforme: menú **Herramientas → Activar escritura en el archivo REAL…** y
escriba ACTIVAR. Desde entonces se escribe en HNOS2026 y los escaneos apuntados pasan a
`C:\ESCANER\PROCESADOS\APUNTADOS`. Nunca se borra ningún escaneo. Se puede volver al modo prueba
desde el mismo menú.

## 5. Si algo falla

- **Herramientas → Comprobar instalación**: dice si encuentra la carpeta, el archivo y el
  lector de texto.
- **Herramientas → Escaneos con error**: archivos que no se han podido leer; se pueden
  reintentar.
- **Herramientas → Actividad**: todo lo que ha hecho el programa.
- El detalle técnico de los errores está en `%LOCALAPPDATA%\HJArchivo\registro\hj_archivo.log`.
- «El archivo está abierto»: cierre HNOS2026 en Excel y vuelva a pulsar Registrar. No se
  habrá escrito nada.

## 6. Privacidad

Todo se hace en el ordenador. Ningún documento ni dato se envía a internet.
