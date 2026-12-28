# LexVeltia · CRM jurídico

LexVeltia es una demostración de CRM para un despacho de abogados. Reúne las fichas de clientes, sus expedientes y los documentos asociados en una aplicación web.

> **Entorno de pruebas:** utiliza únicamente clientes, asuntos y documentos ficticios. No introduzcas datos de personas reales ni información confidencial. La demo no está preparada para producción ni certifica el cumplimiento normativo.

## Alcance

La aplicación permite:

- Acceder con usuario y contraseña.
- Administrar usuarios, roles y contraseñas desde una vista accesible solo a administradores; las cuentas pueden desactivarse sin borrar sus registros.
- Los administradores pueden eliminar lógicamente clientes, expedientes, documentos, tareas, eventos, presupuestos, correos y empleados tras revisar la lista de elementos afectados. No pueden eliminar administradores.
- Crear, editar y buscar fichas de clientes.
- Crear, editar y buscar expedientes vinculados a un cliente.
- Subir y buscar documentos asociados a un cliente y, opcionalmente, a un expediente.
- Descargar documentos después de iniciar sesión.
- Gestionar tareas, citas y vencimientos asignados a cada usuario, con vistas de agenda de día, semana y mes. Calcular de forma orientativa ciertos plazos civiles ficticios en Andalucía.
- Consultar tareas propias o de todo el despacho en un tablero Kanban, filtrarlas por estado y ordenarlas por prioridad. Solo el responsable puede editarlas o cambiar su estado; las tareas de otros usuarios se pueden consultar.
- Consultar los detalles de cada tarea o evento y acceder a su edición; los expedientes muestran los elementos vinculados asignados al usuario.
- Ver avisos personales en el panel y registrar avisos externos simulados al entrar.
- Crear y editar presupuestos ficticios compartidos, vinculados a un cliente y opcionalmente a un expediente, con conceptos, IVA y vista para imprimir.
- Invitar a un cliente al portal, recuperar su acceso y consultar sus expedientes, documentos compartidos y citas autorizadas.
- Enviar correos de texto a destinatarios autorizados y consultar los recibidos, con asociación manual a clientes y expedientes y reenvío opcional.
- Consultar expedientes ficticios y generar borradores con Gemini desde un chat flotante; gestionar presupuestos y preparar correos, tareas y eventos mediante herramientas MCP.

Se admiten archivos PDF, Word, TXT y EML de hasta 10 MB.

Las tareas pueden estar pendientes, en curso o completadas y tener prioridad baja, media, alta o urgente. Las tareas existentes y las nuevas comienzan con prioridad media. Dentro de cada columna se ordenan de urgente a baja, y a igualdad de prioridad por fecha de vencimiento. El responsable puede cambiar el estado arrastrando la ficha o usando su selector.

Los nuevos expedientes reciben automáticamente un número con el año local y un correlativo anual, por ejemplo `2026-001`. La numeración continúa a partir del mayor número existente para ese año, incluidos los expedientes borrados lógicamente; crece a más de tres cifras cuando es necesario. Los números existentes se conservan y no se pueden modificar desde la aplicación.

Las tareas y los eventos solo pueden asignarse a usuarios activos del despacho, no a cuentas del portal. En correos salientes, presupuestos y documentos, el selector de expediente se filtra al elegir un cliente si JavaScript está activado; el servidor comprueba la asociación en cualquier caso.

Los avisos personales incluyen desde hoy hasta siete días naturales después, además de tareas pendientes o en curso y vencimientos pendientes anteriores. Las citas pasadas no generan avisos. La simulación se registra como máximo una vez por elemento y día al abrir el panel; no se envía ningún mensaje real ni se ejecuta en segundo plano. La demo no garantiza avisos oportunos.

### Plazos civiles orientativos

Desde «Calcular plazo civil» en la agenda se puede crear un vencimiento asociado a un expediente y responsable. Introduce la **fecha efectiva** de notificación y la duración en días hábiles; al seleccionar la provincia del órgano judicial se cargan los municipios disponibles en la API de la Junta de Andalucía. Sin JavaScript, utiliza «Cargar municipios de la provincia». Si falla la carga, reinténtala antes de calcular. El motor calcula desde el día siguiente y excluye fines de semana, festivos devueltos por la API, agosto y el período del 24 de diciembre al 6 de enero, ambos inclusive. Antes de guardar, muestra una vista previa con los días excluidos y solicita confirmación; si cambian los datos o el calendario, hay que revisar de nuevo el resultado. Solo admite **plazos civiles ordinarios de 1 a 60 días hábiles**, sin actuaciones urgentes, suspensiones ni habilitaciones especiales. Los vencimientos manuales siguen disponibles.

El cálculo es **orientativo y solo para datos ficticios**. No determina cuándo surtió efecto una notificación, no identifica el plazo aplicable ni sus excepciones, y no calcula la eventual presentación posterior al vencimiento. No contempla otras jurisdicciones, plazos en meses, años u horas, ni cualquier circunstancia no expresamente incluida. El profesional debe revisar el resultado y la normativa; la demo no es apta para gestionar plazos reales.

Se consultan los festivos laborales y locales de la [API de la Junta de Andalucía](https://www.juntadeandalucia.es/datosabiertos/portal/index.php/aplicaciones/buscador-apis/detalle/2422.html), enviando únicamente provincia, municipio y años, no datos del expediente. La API actualiza ambos calendarios en momentos distintos y no certifica que sus resultados estén completos ni que incluyan excepciones judiciales. Si el municipio no figura, falta alguno de los dos tipos de festivos para un año necesario o falla la API, no se presenta la fecha guardada como válida y el plazo se excluye temporalmente de la agenda y de los avisos; se muestra una advertencia con acceso al detalle. Estos controles no garantizan la integridad del calendario.

Al consultar el resumen, agenda, expediente o detalle, se vuelven a consultar los datos y se recalcula el plazo. Si cambia el calendario importado, el resultado se actualiza y queda marcado para revisión hasta que el responsable confirme haberlo revisado. Si la API vuelve a fallar, no se puede confirmar la revisión. El asistente de IA no consulta ni modifica estos plazos calculados; deben gestionarse desde la agenda.

Los presupuestos se numeran automáticamente y permiten hasta 50 conceptos. Cada importe de línea se redondea a céntimos antes de sumar; el IVA se calcula sobre el subtotal y se redondea igualmente a céntimos. El IVA inicial es del 21 % y puede modificarse. Los estados (borrador, enviado, aceptado y rechazado) se cambian manualmente y no impiden la edición ni envían nada. La vista de impresión utiliza el navegador; no se genera PDF en el servidor. Son presupuestos ficticios, no facturas ni garantía de cumplimiento fiscal. Para mantener la asociación, no se puede cambiar el cliente de un expediente con presupuestos vinculados.

El portal es una vista independiente: cada cuenta está vinculada a un cliente y no puede acceder a las pantallas internas ni a expedientes ajenos. Los documentos y citas existentes y nuevos son **privados por defecto**. El despacho puede compartir un documento vinculado a un expediente al subirlo o desde la lista de documentos, y retirar el acceso desde esa misma lista. En el portal solo se muestran y descargan documentos compartidos de expedientes del cliente; las notas internas del documento no se muestran. Las subidas continúan sujetas al almacenamiento efímero de Render.

Al crear o editar una cita vinculada a un expediente, el responsable puede marcarla como visible para el cliente. La agenda del portal muestra las citas compartidas de todos sus expedientes, también las pasadas y canceladas, con título, expediente, fechas y estado, pero sin descripción interna. Los vencimientos, tareas, presupuestos, correos y descripciones internas de los expedientes no se muestran. El asistente no cambia la visibilidad al modificar una cita. Compartir o retirar el acceso no envía notificaciones. Solo un administrador puede desactivar o reactivar el acceso; al desactivarlo se anulan la contraseña y los enlaces anteriores, y para entrar de nuevo hay que enviar otra invitación.

## Tecnología y criterios de desarrollo

El proyecto utiliza Python y Django, PostgreSQL, plantillas HTML, CSS propio y HTMX. Para la ejecución local también puede utilizarse SQLite. HTMX se sirve desde `static/vendor/`, junto con su licencia, sin depender de un CDN externo.

Se prioriza el uso de tecnología libre. Las herramientas de desarrollo y de IA pueden elegirse según las necesidades del proyecto. No es necesario contratar servicios de pago: si una función depende de ellos, puede simularse, indicándolo claramente.

Para cualquier servicio externo, utiliza tus propias claves y nunca las incluyas en el repositorio. Las credenciales de demostración que aparecen a continuación son públicas y no deben reutilizarse en otros servicios.

## Ejecución local

### Con Docker Compose

Requisito: Docker Desktop con Docker Compose.

Desde PowerShell, en la carpeta del proyecto:

```powershell
docker compose up --build
```

La primera ejecución prepara PostgreSQL, aplica las migraciones y crea los registros ficticios. Abre <http://localhost:8000>.

Para detener los servicios, pulsa `Ctrl+C` y ejecuta:

```powershell
docker compose down
```

### Con Python

Requisito: Python 3.10 o posterior.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

Sin `DATABASE_URL`, Django utiliza SQLite local. Para usar PostgreSQL, toma `.env.example` como referencia y configura las variables en tu sesión o entorno; la aplicación no carga automáticamente el archivo `.env`.

### Acceso de demostración

- Empleados: `demo`, `demo_marta`, `demo_diego`, `demo_sofia`, `demo_alvaro` y `demo_ines`
- Administrador: `demo_admin`
- Contraseña inicial para todas las cuentas: `demo-abogados-2026`

Estas cuentas están destinadas exclusivamente a probar la aplicación con datos ficticios. El administrador puede crear usuarios, cambiar su rol o contraseña y activar o desactivar cuentas; debe quedar al menos un administrador activo. Los superusuarios de Django se gestionan fuera de esta vista.

Al desactivar una cuenta se conservan sus tareas y eventos personales, pero no se pueden consultar ni reasignar desde otra cuenta; será necesario reactivarla para acceder a ellos.

El borrado es lógico: los registros, su autoría y los archivos se conservan en el almacenamiento, pero dejan de estar disponibles en la aplicación. Al borrar un cliente también se ocultan sus expedientes, documentos, tareas, eventos, presupuestos y correos asociados, y se desactiva su cuenta del portal. Al borrar un expediente se ocultan sus datos vinculados. Para eliminar un empleado con tareas o eventos activos hay que reasignarlos a otro usuario activo del despacho; los datos que haya creado o modificado conservan su autoría. Las cuentas eliminadas no pueden iniciar sesión ni reactivarse desde la aplicación. Las referencias únicas y los nombres de usuario eliminados siguen reservados. No existe una interfaz de restauración ni una eliminación física o política de conservación; el borrado lógico no es un mecanismo de supresión definitiva de datos.

`seed_demo` carga los datos ficticios desde [`demo.json`](accounts/management/data/demo.json): 20 clientes, cada uno con un expediente, un presupuesto y un documento Word ficticio, y 10 tareas para cada empleado. Los documentos de ejemplo se incluyen en el repositorio y se leen desde el código desplegado, sin depender del almacenamiento temporal de archivos subidos. Son públicos y no tienen valor jurídico. Si se modifican los datos de un expediente, el contenido fijo del documento no cambia automáticamente. Los vencimientos y las fechas de los presupuestos se calculan respecto al día de su creación; no cambian en las ejecuciones posteriores.

El comando configura la contraseña inicial mediante `DEMO_PASSWORD` y `DEMO_USERNAME` permite elegir el nombre inicial de `demo`, que no puede coincidir con ninguna de las otras cuentas de demostración. Las variables se aplican al crear las cuentas, pero no modifican las existentes. Al volver a ejecutar el comando se conservan los cambios en los registros de demostración, incluso si se han renombrado. Si se elimina físicamente uno, el comando lo vuelve a crear; si se elimina lógicamente, se conserva oculto. Los registros de ejemplo anteriores a esta versión se reutilizan cuando se identifican por su nombre o referencia originales. Los datos y teléfonos son inventados y los correos utilizan dominios reservados para pruebas.

## Correo y portal de cliente

El correo real está **desactivado por defecto**. La integración usa la API HTTPS de [Resend](https://resend.com/docs/send-with-python), no SMTP, ya que Render Free bloquea los puertos SMTP salientes. La combinación es viable para pruebas, pero necesita una cuenta y configuración externa. Resend anuncia actualmente un máximo gratuito de 3.000 correos al mes y 100 al día; consulta sus [precios y límites actuales](https://resend.com/pricing). Aceptar un correo no garantiza su entrega.

**No utilices información real o confidencial.** La demo tiene credenciales públicas; cualquiera que entre en el despacho puede ver los correos registrados y enviar texto a las direcciones autorizadas. Solo se deben autorizar buzones de prueba controlados y con consentimiento. Resend indica que los metadatos, registros y datos de cuenta se almacenan en EE. UU. aunque se elija la región de envío europea. El portal y esta infraestructura no están preparados para producción ni garantizan el cumplimiento normativo.

### Configuración

Configura las variables en el entorno del servidor o en Render; Django no carga `.env` automáticamente. No incluyas claves en el repositorio ni las compartas en el chat.

| Variable | Uso |
| --- | --- |
| `MAIL_ENABLED` | `true` habilita los envíos; cualquier otro valor los desactiva. |
| `MAIL_ALLOWED_RECIPIENTS` | Direcciones de prueba autorizadas, separadas por comas. Una lista vacía bloquea **todos** los envíos, incluidos invitaciones, recuperación y reenvíos. |
| `RESEND_API_KEY` | Clave privada de Resend, almacenada como secreto en el servidor. La recepción requiere permisos para consultar correos recibidos. |
| `RESEND_FROM_EMAIL` | Remitente autorizado por Resend, por ejemplo `onboarding@resend.dev` para las pruebas que permite el proveedor. |
| `RESEND_REPLY_TO` | Dirección de recepción a la que se dirigen las respuestas. |
| `RESEND_WEBHOOK_SECRET` | Secreto de firma del webhook de Resend para verificar las notificaciones de recepción. |
| `MAIL_FORWARD_TO` | Buzón opcional para reenviar el texto recibido; también debe figurar en la lista autorizada. |
| `PUBLIC_BASE_URL` | Origen público de la aplicación para los enlaces de acceso, sin ruta ni barra final. En Render debe comenzar por `https://`. |


Para activar la recepción:

1. Obtén la dirección de recepción en Resend y configúrala como `RESEND_REPLY_TO`.
2. Crea en Resend un webhook `email.received` apuntando a `https://TU-ORIGEN/correspondence/webhook/resend/` y guarda su secreto en `RESEND_WEBHOOK_SECRET`. El endpoint verifica la firma y recupera el contenido mediante la API. Sin clave o secreto no funciona.
3. Si deseas reenviar el texto, configura `MAIL_FORWARD_TO` y autoriza esa dirección. El reenvío utiliza Resend y está sujeto a las mismas restricciones de remitente y lista autorizada.
4. Cuando se disponga de un dominio, [Cloudflare Email Routing](https://developers.cloudflare.com/email-service/get-started/route-emails/) puede configurarse por separado: requiere DNS de Cloudflare y un destino verificado. El simple reenvío de Cloudflare no incorpora mensajes al CRM; para ello sigue siendo necesaria la recepción y el webhook de Resend. Revisa los MX existentes antes de modificarlos.

Para invitar a un cliente, añade en su ficha una dirección de prueba autorizada y pulsa «Enviar invitación». El enlace permite establecer la contraseña y caduca a las 24 horas. Si el primer envío falla, la cuenta queda pendiente y puede reenviarse la invitación. El correo de la ficha solo actualiza la cuenta del portal mientras esta está pendiente; una cuenta activada conserva su dirección. La recuperación de acceso usa el mismo servicio y muestra una respuesta genérica para no revelar si existe una cuenta.

Los mensajes recibidos no se asocian automáticamente: el remitente puede estar suplantado y un empleado debe elegir manualmente el cliente y, en su caso, el expediente. Solo se guarda y reenvía texto; no se importan ni reenvían adjuntos. El texto se limita a 20.000 caracteres y la interfaz indica si se ha recortado o convertido desde HTML. Los reenvíos fallidos pueden reintentarse desde el detalle. El servidor limita los intentos de envío a uno cada 30 segundos. Fallos de recuperación se registran en los logs sin mostrar si la cuenta existe.

En Render Free el servicio puede dormirse y tardar en responder al webhook. Resend [reintenta las notificaciones fallidas](https://resend.com/docs/webhooks/retries-and-replays) y permite repetirlas manualmente, pero la recepción no es inmediata ni está garantizada; revisa su panel si falta un mensaje.

## Asistente de IA

El asistente está disponible para empleados y administradores desde el botón flotante, no para clientes del portal. Selecciona un expediente antes de consultar o pedir un borrador. El modelo puede consultar sus datos, presupuestos, documentos, tareas del despacho y eventos asignados al usuario. Puede crear y modificar tareas y eventos propios y presupuestos del expediente **automáticamente**, sin confirmación posterior. En los presupuestos puede añadir, modificar o eliminar conceptos. Los permisos se aplican en el servidor y las acciones ejecutadas se muestran en el chat. Las respuestas y cambios pueden contener errores: revísalos siempre.

También puede preparar correos de texto exclusivamente para el cliente del expediente seleccionado. Su nombre se inserta localmente mediante el marcador `{{cliente}}`; la dirección y la vista previa no se devuelven a Gemini. El usuario debe revisar destinatario, asunto y contenido y confirmar expresamente cada envío o descartar el borrador. Los borradores caducan a las cuatro horas, quedan vinculados al usuario y al expediente y se conservan temporalmente en el navegador; si cambia la dirección del cliente, hay que preparar otro. El envío utiliza las mismas restricciones de configuración, destinatarios autorizados y frecuencia que el correo del CRM. Si falla la confirmación, revisa los correos registrados antes de reintentar el mismo borrador: la aceptación del proveedor no garantiza la entrega.

**Solo datos ficticios.** Las consultas y los resultados de herramientas se envían a Google sin revisión previa. Se ocultan el nombre conocido del cliente, su correo y teléfono, la referencia del expediente y algunos patrones reconocibles, pero la pseudonimización es incompleta y puede no detectar otros nombres, direcciones o datos personales. No introduzcas datos reales ni confidenciales. El contenido de un documento podría incluir instrucciones engañosas para la IA; al estar habilitadas las acciones automáticas, revisa los cambios y utiliza exclusivamente archivos ficticios y de confianza.

La conversación se conserva en `sessionStorage` del navegador, separada por sesión y expediente, hasta cerrar la pestaña; puede borrarse con «Nueva conversación». Los mensajes no se guardan en la base de datos, aunque sí se conservan identificadores de acciones para evitar duplicados al reintentar una misma consulta. El chat requiere JavaScript. No utilices navegadores compartidos para información sensible.

Las respuestas del asistente admiten formato Markdown, como listas, enlaces y texto destacado. El contenido se sanea antes de mostrarse; no se cargan imágenes incluidas en las respuestas. Las bibliotecas Marked 18.4.4 y DOMPurify 3.5.2 se sirven localmente, con sus licencias en `static/vendor`.

Las herramientas MCP se ejecutan dentro de la aplicación mediante FastMCP, sin abrir un servidor MCP público. Pueden leer TXT UTF-8, EML de texto, DOCX y PDF con texto; no realizan OCR ni leen DOC antiguo o archivos protegidos. Se leen hasta 20 páginas de PDF y 12.000 caracteres por documento, y se indica si se recortan. Las listas están limitadas y los archivos efímeros de Render pueden haber desaparecido.

### Configuración y costes

El envío está **desactivado por defecto**. Los [términos de Gemini](https://ai.google.dev/gemini-api/terms) exigen servicios de pago al ofrecer aplicaciones a usuarios del Espacio Económico Europeo, Suiza o Reino Unido. Según Google, la API se considera de pago cuando el proyecto tiene asociada una cuenta de facturación activa. Antes de habilitarla, comprueba los términos y la facturación de tu proyecto; activar la facturación puede generar costes. La demo pública tiene credenciales compartidas, por lo que cualquier empleado de prueba puede consumir la cuota.

Configura en Render o en el entorno del servidor, sin compartir ni guardar la clave en el repositorio:

| Variable | Uso |
| --- | --- |
| `GEMINI_API_KEY` | Clave privada de la API de Gemini. |
| `GEMINI_PAID_TERMS_CONFIRMED` | Pon `true` solo tras verificar que el proyecto tiene facturación activa y cumple las condiciones de Google. Sin esta confirmación no se envían consultas. |

Se usa la API HTTPS de Gemini con `gemini-3.1-flash-lite`, FastMCP y lectores de documentos. El modelo y sus [precios](https://ai.google.dev/gemini-api/docs/pricing) pueden cambiar. La aplicación admite un máximo global de **500 intentos diarios**, incluidos los fallidos, calculados con la fecha de Madrid y compartidos por todos los usuarios y procesos que utilicen la misma base de datos. Una consulta puede requerir hasta tres llamadas a Gemini. La cuota se reinicia al cambiar de día o si se pierde la base de datos descartable. Este límite no garantiza un coste cero ni limita otros usos de la misma clave; configura los controles correspondientes en Google Cloud.

## Vista previa en Render

La demo está disponible en <https://crm-abogados-demo.onrender.com/>. El archivo `render.yaml` define el servicio web Django y una base de datos PostgreSQL gratuitos en Frankfurt. Para desplegar otra instancia, conecta el repositorio a Render mediante un Blueprint y aplica la configuración. WhiteNoise sirve los archivos estáticos.

La vista previa es pública y **descartable**:

- Las cuentas de demostración, incluida la administradora, son públicas y cualquier persona puede utilizarlas para modificar usuarios y datos.
- El servicio web gratuito se duerme tras 15 minutos sin tráfico y puede tardar cerca de un minuto en volver.
- Los documentos de ejemplo incluidos en el repositorio forman parte del despliegue. Los archivos subidos por usuarios se guardan en el sistema efímero y pueden perderse al dormir, reiniciar o desplegar; su ficha en PostgreSQL podría seguir visible aunque el archivo ya no exista.
- El PostgreSQL gratuito está limitado a 1 GB, expira a los 30 días y no tiene copias de seguridad.

Consulta la [documentación de Render sobre sus servicios gratuitos](https://render.com/docs/free) para conocer los límites vigentes.

## Comprobaciones

Con el entorno de Python preparado, ejecuta:

```powershell
python manage.py check
python manage.py test
```

## Referencia funcional

El proyecto toma como referencia pública [Despachator](https://despachator.com/), en particular su organización de clientes, expedientes y documentos:

- [Funcionalidades de Despachator](https://despachator.com/funcionalidades)
- [Guías y vídeos de ayuda](https://despachator.com/ayuda)

No es necesaria una cuenta de Despachator para consultar estos materiales públicos.
