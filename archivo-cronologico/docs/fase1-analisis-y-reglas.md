# Fase 1 – Análisis y reglas de extracción

## 1. Estado de los archivos de referencia

**Recibido (2026-12-28): un documento real del formato 1** (`DI_PRUEBA.pdf`, escaneado con la
Ricoh IM 370: 1 página A4, imagen en blanco y negro de 1 bit a 200 ppp, sin capa de texto).
Ver §7. **PRUEBA.ods y un documento RECYTRACK siguen pendientes.**

Situación inicial: **PRUEBA.ods y las fotografías de los documentos no se habían recibido.** No están en el
repositorio ni en ninguna carpeta del equipo conectada a la sesión. Por eso este
documento separa con claridad:

- **Hechos de la especificación**: estructura de columnas, ejemplos de pesos, reglas
  de negocio. Ya están programados y cubiertos por pruebas.
- **Hipótesis pendientes** (marcadas «H»): requieren ver los archivos reales. Ninguna se
  usa para escribir en el archivo cronológico hasta confirmarse.

Al recibir los archivos, el análisis se ejecuta con una orden (ver §6), sin modificar
los originales.

## 2. Archivo cronológico (hecho de la especificación)

| Elemento | Valor |
|---|---|
| Hoja | `AGENTE_Y_TRANSPORTISTA` |
| Fila de cabeceras | 5 |
| Primera fila de datos | 6 |
| Columnas | A–Z (26), cabeceras exactas en `src/hj_archivo/schema.py` |

Reglas de escritura derivadas:

- Las cabeceras se comparan carácter a carácter (tildes, sufijos «2», «3», «4»… y
  espacios). Si no coinciden, no se escribe.
- DI, NIMA, NIF, ticket, código LER, inscripciones y NUMERO se tratan como **texto**
  para evitar pérdida de ceros iniciales y notación científica. El inspector detecta
  identificadores ya guardados como número (p. ej. `2.80001234520261E+21`).
- Para ODS se manipulará `content.xml` directamente (lxml): solo se insertan filas
  nuevas; estilos, filtros, fórmulas y demás hojas quedan byte a byte intactos. Para
  XLSX se usará openpyxl (limitación conocida: puede descartar gráficos o imágenes
  incrustadas; el inspector lo comprobará antes de habilitar XLSX).

### Hipótesis sobre columnas (estado tras las respuestas del 2026-12-28)

- **H1** – Bloques: G–J = origen del traslado (productor) **confirmado**; K =
  inscripción de Hermanos Jiménez (fija, falta el número); L–O = planta de destino;
  P = «P03/P04» (fija) **confirmado**; Q–T vacías, porque el transportista no se
  registra (pendiente de comprobar con PRUEBA.ods).
- **H2** – V en **kg** **confirmado**.
- **H3** – C = fecha de traslado y W = fecha de entrega **confirmado**; X pendiente.
  El tipo de celda (fecha o texto) se verá en PRUEBA.ods.
- **H4** – A es un correlativo que asigna la aplicación **confirmado**.

## 3. Formato 1 – Documento Identificativo y Carta de Porte (Hermanos Jiménez)

Definición: `config/formatos/hj_carta_porte.yaml` (estado **borrador**).

| Dato | Regla |
|---|---|
| Detección | Contiene «CARTA DE PORTE»; refuerzan «DOCUMENTO IDENTIFICATIVO», «HERMANOS JIMENEZ», «KILOS ESTIMADOS/REALES». Excluye «RECYTRACK». Tolerante a errores de OCR. |
| Cantidad recibida (V) | **Kilos reales**. Nunca kilos estimados, ni siquiera como sustituto: si faltan los reales, V queda pendiente. Ejemplo: 8.500 estimados / 11.440 reales → **11.440 kg**. La diferencia se anota para revisión. |
| Instalación de destino | Opción marcada con X → detección de casillas (fase 2) sobre las opciones reales del impreso (pendientes de ver). |
| Sello inferior | Texto del sello por OCR de la región (fase 2); se usa para comprobar la coherencia con el destino marcado. |
| Aceptación (Y) | Regla aprobada por la empresa: **«SI» cuando aparece el sello del vertedero**. Sin sello detectado queda pendiente. Una firma sola no cuenta. |
| Ticket (B) | Número de la báscula del vertedero, abajo junto al sello. Nunca inventado. |

## 4. Formato 2 – Documento de Identificación de Residuos RECYTRACK

Definición: `config/formatos/recytrack_di.yaml` (estado **borrador**).

Apartados reconocidos como secciones: Operador del traslado · Origen del traslado ·
Destino del traslado · Características del residuo · Transportista · Datos de
aceptación o rechazo. Las mismas etiquetas (Razón social, NIF, NIMA…) se interpretan
según la sección en la que aparecen.

| Dato | Regla |
|---|---|
| Cantidad recibida (V) | Peso del apartado **Aceptación o rechazo**. El de Características es orientativo y nunca sustituye. Ejemplo: 3.500 / 4.340 → **4.340 kg**. |
| Ticket (B) | No se inventa si no aparece. |
| Tratamiento (U) | Si está vacío → pendiente, salvo regla autorizada y verificada. |

## 5. Principios comunes (programados)

1. **Nunca se inventa un valor.** Sin evidencia → vacío y `pendiente`.
2. Cada campo guarda: valor, texto original, confianza, origen (texto PDF, OCR, QR,
   casilla, sello, base de datos, regla, usuario) y página.
3. Confianza de OCR < 80 % → `dudoso`. Dos valores distintos para el mismo campo →
   `contradictorio`.
4. Pesos: «11.440» con punto de miles = 11 440; sin unidad **no se asume** kg ni t;
   valores > 60 000 kg se marcan (confusión kg/t o separadores).
5. Fechas siempre día/mes/año; fechas imposibles o futuras se marcan.
6. NIF/CIF/NIE con dígito de control; NIMA de 10 dígitos con provincia 01–52; LER
   normalizado «17 01 07», con aviso si el asterisco de peligrosidad no cuadra con el
   catálogo.
7. La columna F copia la descripción tal como aparece en el DI (confirmado por la
   empresa); no se toma del catálogo LER.

## 6. Cómo completar el análisis con los archivos reales

1. Copiar PRUEBA.ods, fotografías y PDF en `archivo-cronologico/referencias/`
   (carpeta excluida de Git).
2. Ejecutar `python tools/analizar_referencias.py referencias/ --salida informes/`.
3. El informe JSON contiene: cabeceras encontradas y discrepancias, siguiente fila
   libre, tipos y estilos por columna, fórmulas, filtros, DI duplicados, patrón de
   NUMERO, riesgos de precisión y, por cada documento, texto OCR, QR, formato
   detectado y campos extraídos con su estado.
4. Con ese informe se ajustan las etiquetas de los YAML, se confirman H1–H4 y los
   formatos pasan a estado `validado`.

## 7. Formato 1 validado con un documento real (DI_PRUEBA.pdf)

### Hallazgos

- El escáner produce PDF de imagen (CCITT, 1 bit, 200 ppp): siempre hace falta OCR.
- La página llega inclinada ≈0,5°. El OCR de página completa pierde secciones enteras
  (origen, tabla de residuos) y confunde fechas («30-14-2026»): **no sirve para este
  formulario**.
- El formulario tiene maquetación fija. Se lee **por zonas**: se localizan los bordes
  verticales de las tablas, se endereza con su pendiente exacta y cada campo se recorta
  de su celda. Antes del OCR se borran las líneas de tabla y se amplía la imagen 3×.
- **Nº de DI**: 21 cifras = NIMA del operador (10) + año (4) + secuencia (7). La aplicación
  comprueba esa estructura contra el NIMA del operador y el año de la fecha de traslado.
- **QR**: contiene un enlace con un identificador único del DI en la plataforma emisora.
  Se guarda como huella para detectar duplicados; **la aplicación nunca abre el enlace**.
- **Destino**: cuatro columnas con casilla. La marcada se detecta midiendo la tinta dentro
  del cuadrado impreso (puntuaciones 0 / 0 / 0,33 / 0 en el ejemplo).
- **Sello y ticket**: bajo el formulario. El sello del vertedero se lee por OCR y se compara
  con la instalación marcada (nombre y dominio del correo). El ticket es el número que
  aparece solo en su línea, separado del texto del sello.
- **KG REALES** se escribe sin unidad, con el formato «3.320,00»: la unidad (kg) la da la
  columna. «2500.00 kg» (estimados) usa punto decimal: con cuatro o más cifras antes del
  punto no puede ser separador de miles.
- Una celda con «-» significa «sin dato»: se deja vacía, no se inventa.

### Resultado sobre el documento real

Todos los campos que usa el archivo cronológico se leen correctamente: DI, fechas,
productor, CIF validados por dígito de control, LER, descripción, tratamiento, peso real,
destino marcado (con su CIF, NIMA e inscripción), ticket, sello (aceptación «SI») y QR.
El nombre de la instalación se lee «Ecológicas» en lugar de «Ecológicos»: se corregirá
con el maestro de instalaciones (fase 3). Los valores verificados están en
`referencias/DI_PRUEBA.esperado.json` (fuera de Git) y se comprueban en
`tests/test_documentos_reales.py`.

### Limitación

La plantilla está calibrada con **un único documento**. Hace falta probarla con más
escaneos (otros clientes y destinos, hojas más torcidas, escaneos en gris o a 300 ppp)
antes de darla por estable.

## 8. Archivo cronológico real (PRUEBA.ods)

- Paquete ODS 1.4 sencillo: `content.xml` (≈ 1 MB), `styles.xml`, `meta.xml`, sin fórmulas,
  validaciones ni protección. Hojas: AGENTE_Y_TRANSPORTISTA, Hoja2, Hoja1 (vacías).
- **Cabeceras reales**: B = «NUMERO2» y C = «FECHA2» (no «NUMERO TICKET» / «FECHA»). El
  esquema usa las reales.
- Fila 4: bloques INFORMACIÓN GENERAL · RESIDUOS · OPERADOR (G–K) · ORIGEN (L–P) · DESTINO
  (Q–T) · ACEPTACIÓN · INFORMACIÓN ADICIONAL. Esto corrige la hipótesis anterior: G–K es
  el operador (siempre Hermanos Jiménez) y L–P el productor.
- 2 registros (filas 6–7). Las filas siguientes ya tienen formato de celda (estilos por
  columna): la escritura conserva el estilo de cada celda y solo pone el valor.
- Tipos en los registros: B, E, J, S, V números; C, W, X fechas (formato dd/mm/aaaa);
  resto texto. Se respetan. Un número con cero inicial o más de 15 cifras se escribe como
  texto para no perder precisión.
- Filtro «Tabla1» sobre A5:Z7791.
- Columna A con notas sueltas en filas 2294–5349 sin datos en B–Z: no cuentan como
  registros; la siguiente fila libre se calcula sobre B–Z (fila 8).
- Maestros importados de los registros (`tools/importar_maestros.py` → `datos/maestros.yaml`,
  fuera de Git): plantas de destino por NIF y descripción de F por código LER.

## 9. Escritura comprobada

`tools/registro_prueba.py` procesó DI_PRUEBA.pdf y lo añadió en la fila 8 de una **copia**.
La verificación posterior confirmó que solo cambiaron las celdas de esa fila. LibreOffice
abre la copia y lee la fila con los mismos tipos y formatos que las existentes.

## 10. Segunda tanda de documentos reales (A15477_DI.pdf)

- Un PDF con 3 DI (páginas giradas 270° en el PDF; la 1.ª en color, el resto en blanco y
  negro, 300 ppp). Se separan bien en 3 documentos y la plantilla encaja en los tres.
- Mejoras tras compararlos con el papel:
  - **Ticket**: es el número que queda *debajo* de todo el sello (los números del sello,
    como el teléfono, se descartan). Segunda lectura del recorte del número (×2, una línea):
    si coincide se confirma; si no, se propone la segunda y queda dudoso para revisar.
  - **Tratamiento**: segunda lectura ampliada; en un código de operación «RS» es «R5».
  - **Fechas**: se unen las cifras que el OCR separa («1 6-1 0-2026»).
  - **Corrección a mano en el peso** («1,00 -400»): más de un número en la celda →
    contradictorio, nunca se elige uno solo.
  - **Planta de destino**: se reconoce por CIF, NIMA, nombre, correo o sello
    (`config/plantas.yaml`); basta uno, y si dos apuntan a plantas distintas se bloquea.
- Resultado: los 4 DI reales disponibles se leen correctamente campo a campo (pruebas
  `test_documentos_reales`); lo dudoso queda marcado, no inventado.

## 11. Tercera tanda (DI_A15444.pdf, 5 DI)

- 4 DI a ARECOSUR y 1 a **RECICLADOS ROSTER** (cuarta casilla, rellenada a mano en el
  programa de DI). Roster queda en `config/plantas.yaml` como conocida pero no habilitada.
- **Marco del formulario**: en 2 páginas se perdía un trozo del borde izquierdo y el marco
  salía un 10 % más corto (todas las zonas desplazadas). Ahora se ajusta con la «huella» de
  las 29 líneas horizontales de la tabla (`lineas_referencia`), estable a ±3 px en todos
  los documentos. Las páginas que ya iban bien no cambian.
- **Varias lecturas por celda** (tratamiento, pesos, fechas): si al menos dos coinciden el
  dato queda confirmado; si discrepan, queda en duda con todas las lecturas a la vista.
- La planta también se reconoce por el nombre dentro de la casilla marcada (cuando la
  etiqueta «Razón social» se lee mal).
- Textos: «$.L.» → «S.L.»; signos sueltos al inicio fuera; palabras como «LIMP10» (0 por O)
  quedan en duda.
- Resultado: 9 DI reales; los datos que el OCR aún no lee bien (un CIF con una cifra de
  más, un peso estimado) quedan **marcados**, nunca dados por buenos.
- Tiempo: ≈ 16 s por DI (4 núcleos).
