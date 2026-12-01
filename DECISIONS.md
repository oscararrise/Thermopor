# Decisiones
- Acceso operativo común a usuarios autenticados; administración técnica separada.
- Cantidades enteras, paquetes independientes; despacho completo.
- Reservar antes del despacho, descontar al confirmar la salida física. No devolver inventario automáticamente al anular.
- Formato CONTADO independiente del tratamiento tributario; validación contable pendiente.
- Consecutivo inicial 1 solo desarrollo; migración histórica pendiente.
- Un registro de producción por producto/fecha/turno. Correcciones por movimientos auditados.
- Monolito con un app inicial de dominio; módulos por archivos y posterior separación si aporta valor.
- Repositorio público: no incluir PII ni archivos reales.

- Django Axes con bloqueo temporal de intentos por usuario/IP. Validar IP real si se instala proxy inverso; no confiar en encabezados arbitrarios.
- Gráficos Chart.js y Tailwind se construyen localmente con npm; la aplicación mantiene CSS y datos legibles si no se construyen.
- Cartera bloquea reexportación automática de flete ya confirmado; no equivale a pago. Reapertura/reversión requiere revisión contable.

- Campo R. SISTEMA del formato CONTADO queda en blanco hasta definir su significado. Datos corporativos del membrete se toman de la página 7; validar antes de emisión real.
- Los cálculos monetarios del navegador son orientativos, nunca fuente de verdad.

- Lotes de producción se guardan de forma atómica, en orden de producto, con una fila por SKU y turno. Los reintentos del formulario de pedido conservan el mismo UUID para evitar duplicación. Transporte/factura incrementan versión para evitar escritura obsoleta.
