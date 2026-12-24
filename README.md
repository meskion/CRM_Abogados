# LexVeltia · CRM jurídico

LexVeltia es una demostración de CRM para un despacho de abogados. Reúne las fichas de clientes, sus expedientes y los documentos asociados en una aplicación web.

> **Entorno de pruebas:** utiliza únicamente clientes, asuntos y documentos ficticios. No introduzcas datos de personas reales ni información confidencial. La demo no está preparada para producción ni certifica el cumplimiento normativo.

## Alcance

La aplicación permite:

- Acceder con usuario y contraseña.
- Administrar usuarios, roles y contraseñas desde una vista accesible solo a administradores; las cuentas pueden desactivarse sin borrar sus registros.
- Crear, editar y buscar fichas de clientes.
- Crear, editar y buscar expedientes vinculados a un cliente.
- Subir y buscar documentos asociados a un cliente y, opcionalmente, a un expediente.
- Descargar documentos después de iniciar sesión.
- Gestionar tareas, citas y vencimientos manuales asignados a cada usuario, con vistas de agenda de día, semana y mes.
- Consultar tareas propias o de todo el despacho en un tablero Kanban, filtrarlas por estado y ordenarlas por prioridad. Solo el responsable puede editarlas o cambiar su estado; las tareas de otros usuarios se pueden consultar.
- Consultar los detalles de cada tarea o evento y acceder a su edición; los expedientes muestran los elementos vinculados asignados al usuario.
- Ver avisos personales en el panel y registrar avisos externos simulados al entrar.
- Crear y editar presupuestos ficticios compartidos, vinculados a un cliente y opcionalmente a un expediente, con conceptos, IVA y vista para imprimir.

Se admiten archivos PDF, Word, TXT y EML de hasta 10 MB.

Las tareas pueden estar pendientes, en curso o completadas y tener prioridad baja, media, alta o urgente. Las tareas existentes y las nuevas comienzan con prioridad media. Dentro de cada columna se ordenan de urgente a baja, y a igualdad de prioridad por fecha de vencimiento. El responsable puede cambiar el estado arrastrando la ficha o usando su selector.

Los avisos personales incluyen desde hoy hasta siete días naturales después, además de tareas pendientes o en curso y vencimientos pendientes anteriores. Las citas pasadas no generan avisos. La simulación se registra como máximo una vez por elemento y día al abrir el panel; no se envía ningún mensaje real ni se ejecuta en segundo plano. Los vencimientos deben introducirse y revisarse manualmente: la demo no calcula plazos procesales ni garantiza avisos oportunos.

Los presupuestos se numeran automáticamente y permiten hasta 50 conceptos. Cada importe de línea se redondea a céntimos antes de sumar; el IVA se calcula sobre el subtotal y se redondea igualmente a céntimos. El IVA inicial es del 21 % y puede modificarse. Los estados (borrador, enviado, aceptado y rechazado) se cambian manualmente y no impiden la edición ni envían nada. La vista de impresión utiliza el navegador; no se genera PDF en el servidor. Son presupuestos ficticios, no facturas ni garantía de cumplimiento fiscal. Para mantener la asociación, no se puede cambiar el cliente de un expediente con presupuestos vinculados.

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

`seed_demo` carga los datos ficticios desde [`demo.json`](accounts/management/data/demo.json): 20 clientes, cada uno con un expediente y un presupuesto, y 10 tareas para cada empleado. Los vencimientos y las fechas de los presupuestos se calculan respecto al día de su creación; no cambian en las ejecuciones posteriores.

El comando configura la contraseña inicial mediante `DEMO_PASSWORD` y `DEMO_USERNAME` permite elegir el nombre inicial de `demo`, que no puede coincidir con ninguna de las otras cuentas de demostración. Las variables se aplican al crear las cuentas, pero no modifican las existentes. Al volver a ejecutar el comando se conservan los cambios en los registros de demostración, incluso si se han renombrado. Si se elimina uno, el comando lo vuelve a crear; los registros de ejemplo anteriores a esta versión se reutilizan cuando se identifican por su nombre o referencia originales. Los datos y teléfonos son inventados y los correos utilizan dominios reservados para pruebas.

## Vista previa en Render

La demo está disponible en <https://crm-abogados-demo.onrender.com/>. El archivo `render.yaml` define el servicio web Django y una base de datos PostgreSQL gratuitos en Frankfurt. Para desplegar otra instancia, conecta el repositorio a Render mediante un Blueprint y aplica la configuración. WhiteNoise sirve los archivos estáticos.

La vista previa es pública y **descartable**:

- Las cuentas de demostración, incluida la administradora, son públicas y cualquier persona puede utilizarlas para modificar usuarios y datos.
- El servicio web gratuito se duerme tras 15 minutos sin tráfico y puede tardar cerca de un minuto en volver.
- Los archivos subidos se guardan en el sistema efímero del servicio y pueden perderse al dormir, reiniciar o desplegar. La ficha del documento en PostgreSQL podría seguir visible aunque el archivo ya no exista.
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
