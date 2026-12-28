# LexVeltia · CRM jurídico

## Descripción

LexVeltia es una demostración de CRM para un despacho de abogados. Reúne las fichas de clientes, sus expedientes y los documentos asociados en una aplicación web.

> **Entorno de pruebas:** utiliza únicamente clientes, asuntos y documentos ficticios. No introduzcas datos de personas reales ni información confidencial. La demo no está preparada para producción ni certifica el cumplimiento normativo.

Incluye gestión de usuarios, agenda y tareas, presupuestos, correo, un portal para clientes y un asistente de IA opcional. Consulta el [alcance](https://github.com/meskion/CRM_Abogados/wiki/Alcance) y la [documentación completa](https://github.com/meskion/CRM_Abogados/wiki) en la wiki.

## Organización del repositorio y del proyecto

El proyecto utiliza Python y Django, PostgreSQL, plantillas HTML, CSS propio y HTMX. También admite SQLite para ejecución local. Las aplicaciones Django agrupan sus modelos, vistas, formularios, migraciones y pruebas según corresponda:

- [`accounts/`](accounts/): usuarios, permisos, borrado lógico y datos de demostración.
- [`clients/`](clients/), [`matters/`](matters/) y [`documents/`](documents/): clientes, expedientes y documentos.
- [`agenda/`](agenda/) y [`budgets/`](budgets/): tareas, citas, plazos y presupuestos.
- [`correspondence/`](correspondence/) y [`portal/`](portal/): correo y acceso para clientes.
- [`ai_assistant/`](ai_assistant/): chat, herramientas MCP y lectura de documentos.
- [`config/`](config/): configuración y rutas principales de Django.
- [`templates/`](templates/) y [`static/`](static/): plantillas, estilos, JavaScript y bibliotecas distribuidas localmente en `static/vendor/`. `staticfiles/` contiene archivos estáticos recopilados para despliegue.
- [`manage.py`](manage.py), [`requirements.txt`](requirements.txt), [`Dockerfile`](Dockerfile), [`docker-compose.yml`](docker-compose.yml) y [`render.yaml`](render.yaml): comandos, dependencias y configuración de ejecución y despliegue.

HTMX se sirve desde `static/vendor/`, junto con su licencia, sin depender de un CDN externo. Se prioriza el uso de tecnología libre. Las credenciales de demostración que aparecen son públicas y no deben reutilizarse en otros servicios.

## Uso de IA durante el desarrollo

Se ha utilizado **GitHub Copilot en VS Code** como apoyo para implementar y revisar código, preparar pruebas y actualizar documentación. Las propuestas generadas deben revisarse y validarse antes de incorporarlas al proyecto.

Este uso es independiente del [asistente de IA de la aplicación](https://github.com/meskion/CRM_Abogados/wiki/Asistente-de-IA), que utiliza Gemini.

## Futuras mejoras propuestas

Muchos de los servicios desarrollados no están preparados para producción y un primer paso serían mejoras para pulirlos:

- Incorporar almacenamiento persistente para los documentos y copias de seguridad recuperables.
- Añadir restauración de registros borrados lógicamente y definir políticas de conservación y eliminación definitiva.
- Ampliar los permisos y la trazabilidad de las acciones realizadas en el despacho.
- Implementar avisos automáticos en segundo plano, en lugar de limitarse a la simulación actual.
- Ampliar y validar el cálculo orientativo de plazos para más supuestos y jurisdicciones.

Más alla de estás mejoras, el enfoque de desarrollo habría estado en investigar casos de uso especificos del sector jurídico que puedan automatizarse o apoyarse en flujos de trabajo con IA.
