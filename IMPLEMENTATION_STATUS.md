# Estado 0.1.0
Código de desarrollo publicado, no versión productiva.
- Modelos y migraciones; catálogos, pedidos, historial, producción individual y por lote, inventario, reservas, despachos, factura externa, dos remisiones, logo, dashboard comercial/operativo, reportes y cartera escritos.
- Protección Axes, auditoría antes/después en operaciones y catálogos, seed sintético, reconciliación de inventario, scripts Windows/Linux y build frontend.
- CI anterior aprobado en SQLite y PostgreSQL; nuevas pruebas de integración, navegador, lote, idempotencia deben verificarse en GitHub Actions para el commit entregado.
- Pendientes empresariales: condición tributaria, R. SISTEMA, consecutivo/migración histórica, reapertura/reexportación de fletes, parciales.
- Pendientes técnicos: validación funcional de usuarios reales, concurrencia simultánea PostgreSQL, seguridad y backups de producción, cobertura de todas las variantes de Excel, normalización completa del catálogo nacional de ciudades. No usar en producción sin aceptación.
