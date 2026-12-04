# Preferencias de interfaz y deshacer seguro

## Idioma

El selector de idioma está en **Settings**. Permite elegir Español o English. La selección se guarda en `%APPDATA%/CatchEtude/lang.json` y se aplica a la interfaz principal y a sus componentes sin reiniciar el servicio.

## Confirmación antes de deshacer

La confirmación está activada por defecto. Al solicitar Undo desde la barra de herramientas, el menú contextual o la bandeja, CatchEtude muestra un diálogo con el nombre, la ruta y la miniatura o icono del elemento que se modificará.

Cuando **Desenfocar / Blur** está activo, la vista previa del diálogo usa el mismo desenfoque de seguridad que las demás miniaturas de CatchEtude. El botón **Cancel** es el predeterminado del teclado para reducir confirmaciones accidentales.

En Settings se puede desactivar **Ask for confirmation before undoing an action**. Al hacerlo, Undo vuelve a ejecutarse inmediatamente, como en el comportamiento anterior. La configuración se guarda en `%APPDATA%/CatchEtude/config.json`.

## Desenfoque en la barra de estado

El control de desenfoque y su nivel (1–255) aparecen en el extremo derecho de la barra de estado. Se conserva el guardado del estado activo y la actualización de las miniaturas de la cola y del archivo seleccionado.
