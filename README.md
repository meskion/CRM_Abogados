# LexVeltia · CRM jurídico

Demo de CRM para un despacho de abogados. 

> **Solo para pruebas.** Usa únicamente los registros y documentos ficticios incluidos o creados por ti. No introduzcas datos de personas reales ni información confidencial.

## Funciones

- Inicio de sesión.
- Crear, editar y buscar clientes.
- Crear, editar, buscar y vincular expedientes a clientes.
- Subir y buscar documentos vinculados a un cliente y, opcionalmente, a un expediente.
- Descargar documentos únicamente después de iniciar sesión.
- La interfaz limita las cargas a PDF, Word, TXT y EML de hasta 10 MB.

## Ejecutar localmente con Docker

Requisitos: Docker Desktop con Docker Compose.

Desde PowerShell, en la carpeta del proyecto:

```powershell
docker compose up --build
```

La primera ejecución prepara PostgreSQL, aplica las migraciones y crea los registros ficticios. Abre <http://localhost:8000>.

Credenciales locales de demostración:

- Usuario: `demo`
- Contraseña: `demo-abogados-2026`

El usuario y contraseña son públicos y están pensados únicamente para datos ficticios. No reutilices esa contraseña en ningún otro servicio.

Para detener los servicios, pulsa `Ctrl+C` y ejecuta:

```powershell
docker compose down
```

## Ejecutar Django directamente

Python 3.10 o posterior:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

Sin `DATABASE_URL`, Django usa SQLite local. Para PostgreSQL, copia `.env.example` a `.env` y configura las variables en tu sesión o entorno; nunca subas secretos al repositorio.

## Vista previa gratuita en Render

`render.yaml` define el servicio web Django y un Postgres gratuito en Frankfurt. Para desplegarlo, conecta el repositorio a Render mediante un Blueprint y aplica la configuración. La guía oficial de Render para Django usa WhiteNoise para los archivos estáticos.

La vista previa es pública y **descartable**:

- El servicio web gratuito se duerme tras 15 minutos sin tráfico y puede tardar cerca de un minuto en volver.
- Los archivos subidos se guardan en el sistema efímero del servicio y pueden perderse al dormir, reiniciar o desplegar. La ficha del documento en Postgres podría seguir visible aunque el archivo ya no exista.
- El Postgres gratuito está limitado a 1 GB, expira a los 30 días y no tiene copias de seguridad.
- No subas datos reales, documentos confidenciales ni secretos. La demo no es un servicio de producción ni certifica cumplimiento normativo.

En Render también se muestra el acceso ficticio `demo` / `demo-abogados-2026`. Al ser público, cualquiera puede acceder a la cuenta de demostración.

HTMX se sirve desde `static/vendor/` para que las búsquedas dinámicas no dependan de un CDN externo. Su licencia se incluye junto al archivo.

## Comprobaciones

```powershell
python manage.py check
python manage.py test
```
