# ForeverAIRP

[English](../README.md) · [Русский](README.ru.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Español](README.es.md)

ForeverAIRP traduce mensajes de jugadores y PNJ en WoW Forever. El lápiz junto a cada línea del chat permite traducirla o preparar una respuesta en el idioma de tu personaje. El asistente de Windows procesa la solicitud en segundo plano.

## Instalación

1. Copia la carpeta completa `addon\ForeverAIRP` a `Interface\AddOns` del cliente Forever. Comprueba que existe `Interface\AddOns\ForeverAIRP\ForeverAIRP.toc` y activa el addon en la selección de personaje. El TOC declara la interfaz `16001`. Para consultar la versión del cliente, usa `/dump select(4, GetBuildInfo())`.
2. Ejecuta `dist\ForeverAIRP.exe` en Windows. Puedes copiar el ejecutable a otro equipo. Al actualizar, sustituye toda la carpeta del addon y reinicia el juego y el asistente.

Para usar el código fuente, instala Python 3.11 o posterior con Tk. Ejecuta estos comandos en PowerShell desde la raíz del proyecto.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m foreverairp
```

Con Python de 64 bits, `.\build-exe.ps1` descarga las dependencias y genera `dist\ForeverAIRP.exe` con su icono, traducciones, sonidos y bibliotecas de voz. Para usar tu propia imagen, ejecuta `.\build-exe.ps1 -IconPath '.\icono.png'` con un PNG cuadrado de al menos 256 × 256 píxeles o un ICO.

En el equipo de compilación, activa **tcl/tk and IDLE** en el instalador de Python para Windows. Antes de reemplazar el EXE en `dist`, el script abre la interfaz con un perfil temporal y comprueba que Tcl/Tk se carga desde el propio ejecutable. Puedes copiarlo a un equipo sin Python.

## Conexión e idiomas

El addon adopta el idioma de los textos del cliente WoW. El asistente utiliza inicialmente el idioma de Windows. En **Idiomas y entrada → Idioma de la interfaz (tras reiniciar)** puedes elegir inglés, ruso, alemán, francés o español. Guarda los ajustes y reinicia el asistente. Para otros idiomas del sistema se utiliza el inglés. El idioma de origen (`auto` para detectar), el idioma de traducción del chat y el de tus respuestas se configuran por separado.

- **Servidor HTTP compatible.** En **Conexión**, introduce la URL base, por ejemplo `http://127.0.0.1:1234/v1`, y la clave si hace falta. Carga la lista de modelos o escribe el identificador. El asistente usa `GET /models` y `POST /chat/completions`. Un modelo multilingüe local que responda en JSON permite procesar la traducción en tu equipo.
- **Plan de ChatGPT.** Inicia sesión en el navegador, autoriza el uso del plan y selecciona un modelo del catálogo de tu cuenta. **Añadir cuenta** permite registrar otra. Al cambiar de cuenta se actualiza la lista de modelos. Los proveedores remotos reciben el mensaje seleccionado y su contexto. [Inicio de sesión](https://developers.openai.com/siwc/token-sharing-open-source/sign-in) · [Modelos de la cuenta](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference)
- **Proxy.** Las solicitudes, el inicio de sesión y la descarga de Whisper siguen los ajustes de proxy de Windows, incluidas las excepciones, PAC, WPAD y las redirecciones. Las conexiones de bucle local son directas. Con `$env:FOREVERAIRP_PROXY_MODE = 'environment'` antes de iniciar se aplican `HTTP_PROXY`, `HTTPS_PROXY` y `NO_PROXY`. Para protocolos sin una variable específica decide Windows. [Proxy de Windows](https://learn.microsoft.com/en-us/windows/win32/api/winhttp/nf-winhttp-winhttpopen)

Los ajustes se guardan en `%LOCALAPPDATA%\ForeverAIRP\settings.json`. Cada clave se asocia a la URL base del servidor. Windows DPAPI protege las claves y los registros de ChatGPT en archivos independientes.

## Traducir y responder en el juego

1. Abre la ventana con clic izquierdo en el icono del minimapa o con `/fairp`. El clic derecho abre los ajustes. Arrastra el icono por el borde para recolocarlo.
2. Pulsa el lápiz de la línea que te interesa. La sesión activa muestra el mensaje original, el autor y el canal. Elige **Traducir**, **Responder** o **Responder rol**. Cada acción actualiza el campo **Solicitud**. Pulsa **Ctrl+C**. Un sonido corto confirma la recepción.
3. Tras la señal ascendente, pulsa **Ctrl+V** en **Solicitud** o en **Traducción del mensaje**. Si pediste una respuesta, verás el texto para el chat y su traducción para revisarlo. El modo de rol aplica el estilo del personaje o la instrucción general.
4. Si editas la respuesta, se borra su traducción anterior. Pulsa **Traducir respuesta** para comprobar la nueva redacción. **Insertar en el chat** rellena el campo de entrada. Revisa el canal y pulsa **Intro** para publicar. Los mensajes largos se insertan en partes de hasta 255 bytes. Pulsa de nuevo después de enviar cada parte. **Ctrl+A**, **Ctrl+C** copia un campo completo.

### Escribir un mensaje y gestionar sesiones

Selecciona **Mi mensaje** en cualquier sesión y escribe en **Tu texto**. Usa **Traducir** para una traducción normal o **Traducir rol** para aplicar el estilo del personaje. Ambas acciones usan el idioma de los mensajes salientes. Copia la solicitud, espera la señal y pega el resultado. Revisa o edita **Traducción para el chat** antes de insertarla. **Escribir otro** inicia otro mensaje. **Mensaje del chat** recupera al interlocutor seleccionado. Cada pestaña conserva su modo y borrador.

La sesión activa aparece subrayada en dorado. El **+** junto a las pestañas abre otra conversación. **Eliminar sesión** pide confirmar su número y elimina el historial y el borrador de esa pestaña. Al eliminar la última, se abre una sesión vacía. Cerrar y volver a abrir la ventana crea otra sesión. Las anteriores siguen disponibles hasta que las elimines o recargues la interfaz. **−** y **+** en la cabecera contraen y expanden la ventana. El tamaño expandido es fijo y los textos largos se desplazan dentro de su campo.

**Historial** muestra los interlocutores, los mensajes originales y las respuestas. Al insertar en el chat se sustituye la propuesta de la IA por el texto del campo Respuesta en ese momento. **Incluir historial** adjunta los turnos anteriores de la sesión a la solicitud. Si se alcanza el límite de 49.152 caracteres, se envían los turnos completos más recientes. Puedes cambiar el valor por defecto para sesiones nuevas con clic derecho en el minimapa.

### Seguir una operación

**Listo para el juego** muestra la hora, el estado, la acción, el autor y el texto de cada operación. Los iconos de colores indican **En espera → Leyendo → Traduciendo → Entregado**. La lectura comienza al recoger el paquete del portapapeles y comprobar sus metadatos. Entregado confirma que se escribió el resultado en el portapapeles. La cola, la espera de voz, los problemas de portapapeles y los fallos también se indican.

Haz doble clic en una fila o selecciónala y pulsa **Intro**. Los detalles muestran el historial de estados con su hora, el original, el resultado y los paquetes completos. Copia el paquete de solicitud para reintentarlo o el de resultado para pegarlo en el juego. El asistente detecta la marca `FARP2;Q,` y comprueba el contenido y el número de cambios bajo el mismo bloqueo de Windows antes de escribir `FARP2;R,`. Si copiaste otra cosa, **Portapapeles modificado** indica que puedes recuperar el resultado desde los detalles. Una solicitud ya procesada se puede volver a entregar desde la memoria local, incluso tras reiniciar. El addon compara la operación y los identificadores de la solicitud y del mensaje para actualizar la sesión correcta.

### Registro, perfil y voz

- `/fairp journal` ofrece explicaciones, tres opciones de respuesta, mensajes propios y voz. `/fairp history` muestra traducciones filtradas por canal. `/fairp draft` permite editar e insertar las partes de un mensaje. `/fairp import` prepara el campo para recibir el resultado y `/fairp export` prepara una traducción.
- En **Memoria del personaje**, elige o introduce el nombre completo del personaje. Guarda su historia, forma de hablar, trasfondo del mundo y glosario. El estilo personal tiene prioridad. Los perfiles y resultados están en `%LOCALAPPDATA%\ForeverAIRP\context.sqlite3`. Las solicitudes antiguas y las acciones del registro pueden incluir hasta ocho mensajes del mismo interlocutor y canal.
- Activa `/chatlog` y elige `Logs\WoWChatLog.txt` en **Idiomas y entrada**. **Leer líneas nuevas** empieza al final del archivo. Selecciona las líneas con Ctrl o Mayús, tradúcelas y copia los resultados para `/fairp legacyimport`. Para el intercambio manual FARP1, `/fairp legacy` exporta hasta ocho líneas pendientes.
- Descarga **Whisper small (486 MB)** o elige una carpeta con un modelo CTranslate2 local. La descarga verifica los archivos y permite aprovechar los ya verificados al reintentar. Desde el código fuente, instala `.\.venv\Scripts\python.exe -m pip install -e ".[voice]"`. Copia una solicitud de **Voz** del registro. Cuando el micrófono esté listo, mantén **F8** mientras hablas y suelta para reconocer hasta 60 segundos de audio. El audio se procesa localmente. El proveedor recibe la transcripción y el contexto. Al desactivar el micrófono se libera la cola. Fuera de una solicitud de voz, el dictado aparece en el borrador. Windows también puede leer las traducciones en voz alta. [Modelo Whisper](https://huggingface.co/Systran/faster-whisper-small/tree/536b0662742c02347bc0e980a01041f333bce120)

## Pruebas

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\build\venv\Scripts\python.exe -m unittest discover -s tests -p test_build.py -v
```

Las pruebas ejecutan los archivos Lua del addon con una API de juego simulada, Tk, un servidor HTTP local y muestras PCM cortas. En el juego, comprueba un mensaje de jugador y de PNJ, una respuesta editada, el cambio de sesión y la publicación manual. Prueba el micrófono y el proveedor con tu propia configuración.
