# Integración de iconos de personaje con AnuarySignature

## Cambio de icono en CatchEtude

El menú contextual de una carpeta de personaje permite abrir, seleccionar y asignar por separado el icono principal (`icon_path`) y el icono secundario (`icon_snd_path`) cuando la clasificación usa metadatos de personaje y existe una credencial JSON válida. La galería visual abre inicialmente en la carpeta interna del personaje (la carpeta primaria cuando se heredan iconos), con miniaturas y vista previa ampliada. La lectura se realiza en un worker y solo examina esa carpeta, sin recorrer subdirectorios automáticamente. La cuadrícula ordena primero las carpetas y después las imágenes con comparación lógica equivalente a Windows Explorer (por ejemplo, 2 antes de 10). La enumeración y la decodificación se realizan en un worker, nunca en el hilo gráfico. La cuadrícula se construye en lotes pequeños mediante el event loop; el worker espera a que cada lote se procese antes de enviar el siguiente lote de miniaturas. Así se limita la carga pendiente de imágenes y cada ciclo de eventos puede atender repintado e interacción. El estado muestra `[completados/total]`; los archivos que no puedan decodificarse se retiran de la cuadrícula y cuentan como procesados. La validación previa de la credencial se difiere al worker de cambio de icono para evitar recorrer la carpeta en el hilo gráfico antes de mostrar el selector.

Si la imagen seleccionada ya está dentro de la carpeta canónica del personaje o en una de sus subcarpetas, el archivo se conserva en su sitio y el campo elegido (`icon_path` o `icon_snd_path`) guarda su ruta relativa interna. Si se eligió desde otra carpeta, la imagen se mueve a la carpeta canónica del personaje. Si una clasificación secundaria hereda iconos, se utiliza la carpeta del personaje de la clasificación primaria. CatchEtude crea un nombre de destino único para no sobrescribir imágenes existentes. Para que el recurso pueda respaldarse con el servicio actual de Structure, se exige un archivo con contenido y un tamaño máximo de 25 MiB.

El JSON se actualiza mediante escritura temporal y reemplazo atómico. La propiedad de `character_data` seleccionada almacena el nombre relativo del archivo dentro de la carpeta del personaje. Los valores del icono principal y el secundario son independientes.

## Usar la imagen activa desde el menú contextual

En el menú contextual de una carpeta de personaje aparecen **Usar esta imagen activa como icono de esta carpeta** y **Usar esta imagen activa como icono secundario de esta carpeta**. La acción se habilita únicamente cuando CatchEtude está en estado de decisión y el archivo activo tiene una extensión de imagen compatible.

Al confirmar, CatchEtude primero suspende y limpia la vista previa de la imagen activa; después reserva el archivo en StateManager y lo traslada a la carpeta canónica del personaje. El worker comprueba que el contenido sea realmente una imagen decodificable. Tras moverla, verifica que el archivo exista físicamente dentro de la carpeta del personaje y calcula el campo solicitado (`character_data.icon_path` o `character_data.icon_snd_path`) desde esa ruta de destino confirmada; nunca persiste la ruta prevista antes del movimiento. Si Windows devuelve una violación temporal de uso compartido o bloqueo (WinError 32/33), el worker reintenta durante un máximo aproximado de seis segundos y limpia cualquier copia parcial de un movimiento entre unidades. Si el bloqueo persiste o la validación falla, conserva el original y lo devuelve a la cola. Cuando la operación termina correctamente, el archivo deja de estar en la cola activa.

El movimiento y el cambio de icono se registran en el historial existente. Deshacer devuelve el archivo a su ubicación original y restaura únicamente el campo de icono que se modificó. La actualización de miniatura y la notificación a AnuarySignature reutilizan el mismo flujo que el selector visual.

## Historial de deshacer

La operación se registra en el historial e incluye la ruta de la imagen y el campo de icono modificado y su valor anterior. Si la imagen ya estaba dentro de la carpeta del personaje, no se mueve ni se renombra y el deshacer restaura solo el campo de icono correspondiente en un worker. Si venía de otra carpeta, se devuelve a su ubicación original mediante el flujo de deshacer existente y se restaura el campo de icono correspondiente.
- se refresca la miniatura de la clasificación activa;
- se notifica el estado restaurado a AnuarySignature.

## Comunicación local

CatchEtude se conecta al endpoint QLocalServer de AnuarySignature llamado AnuarySignatureCharacterServer usando QLocalSocket. Cada solicitud es un objeto JSON UTF-8 seguido por un salto de línea.

La solicitud lleva cmd=refresh_character, credential_path, icon_field, icon_value, folder_name, year y operation_id. Las solicitudes antiguas que solo incluyen icon_path siguen tratándose como actualizaciones del icono principal. AnuarySignature valida el campo permitido y comprueba que el valor recibido coincida con la credencial.

AnuarySignature inicia el endpoint después de completar la indexación inicial. Para cada evento:
1. actualiza únicamente el personaje afectado en CharacterManager;
2. invalida las cachés de imagen y pixmap;
3. vuelve a dibujar el visor sin ejecutar un escaneo completo;
4. ejecuta CharacterCredentialBackupService en un worker de fondo;
5. responde a CatchEtude después de terminar el respaldo local en Structure.

## Reintentos y publicación

Si AnuarySignature no está abierto, CatchEtude conserva las solicitudes en el archivo de cola local de AppData y reintenta cada 20 segundos. Los errores temporales del respaldo también quedan pendientes. Los errores permanentes de validación se notifican y se retiran de la cola.

Este flujo no crea commits ni ejecuta push. Structure mantiene los cambios locales hasta que el usuario utilice el procedimiento normal de publicación.
