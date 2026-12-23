# LexVeltia · CRM jurídico

LexVeltia es una demostración de CRM para un despacho de abogados. Reúne las fichas de clientes, sus expedientes y los documentos asociados en una aplicación web.

> **Entorno de pruebas:** utiliza únicamente clientes, asuntos y documentos ficticios. No introduzcas datos de personas reales ni información confidencial. La demo no está preparada para producción ni certifica el cumplimiento normativo.

## Alcance

La aplicación permite:

- Acceder con usuario y contraseña.
- Crear, editar y buscar fichas de clientes.
- Crear, editar y buscar expedientes vinculados a un cliente.
- Subir y buscar documentos asociados a un cliente y, opcionalmente, a un expediente.
- Descargar documentos después de iniciar sesión.
- Gestionar tareas, citas y vencimientos manuales asignados a cada usuario, con vistas de agenda de día, semana y mes.
- Consultar los detalles de cada tarea o evento y acceder a su edición; los expedientes muestran los elementos vinculados asignados al usuario.
- Ver avisos personales en el panel y registrar avisos externos simulados al entrar.

Se admiten archivos PDF, Word, TXT y EML de hasta 10 MB.

Los avisos incluyen desde hoy hasta siete días naturales después, además de tareas y vencimientos pendientes anteriores. Las citas pasadas no generan avisos. La simulación se registra como máximo una vez por elemento y día al abrir el panel; no se envía ningún mensaje real ni se ejecuta en segundo plano. Los vencimientos deben introducirse y revisarse manualmente: la demo no calcula plazos procesales ni garantiza avisos oportunos.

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

- Usuario: `demo`
- Contraseña: `demo-abogados-2026`

Esta cuenta está destinada exclusivamente a probar la aplicación con datos ficticios.

## Vista previa en Render

La demo está disponible en <https://crm-abogados-demo.onrender.com/>. El archivo `render.yaml` define el servicio web Django y una base de datos PostgreSQL gratuitos en Frankfurt. Para desplegar otra instancia, conecta el repositorio a Render mediante un Blueprint y aplica la configuración. WhiteNoise sirve los archivos estáticos.

La vista previa es pública y **descartable**:

- La cuenta de demostración es pública y cualquier persona puede acceder a ella.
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
