# Indicadores analíticos

## Reglas comerciales

- **Ventas facturadas antes de IVA:** suma de `OrderItem.subtotal` de pedidos `INVOICED`, filtrados por `InvoiceReference.date`. No representa recaudo y excluye anulados.
- **Pedidos recibidos:** pedidos distintos por `Order.created_at`; no se presentan como ventas.
- **Ticket promedio:** ventas facturadas antes de IVA / pedidos facturados distintos. Cuando el denominador es cero, el valor es cero.
- **Comparación:** compara las fechas de factura del intervalo seleccionado con el intervalo inmediatamente anterior de igual duración. Sin fechas inicial y final no se calcula variación.
- **Clientes nuevos:** clientes creados (`Customer.created_at`) durante el intervalo; es un alta de maestro, no una primera compra.
- **Clientes activos:** clientes distintos con pedido facturado en el intervalo. **Recurrentes:** clientes con más de un pedido facturado en ese intervalo.
- **IVA:** `Order.includes_vat` separa la operación con/sin IVA; la modalidad de remisión no se interpreta como tratamiento tributario.
- **Flete:** suma `Dispatch.freight_total` y `Dispatch.freight_thermopor` una sola vez por pedido, usando fecha efectiva del despacho.
- **Precio histórico:** `OrderItem.unit_price` conservado en cada pedido facturado; no se sustituye por `Product.list_price`.
- **Pareto:** participación acumulada de las ventas de todos los clientes, ordenados por venta neta. El gráfico muestra los diez primeros y el KPI indica cuántos clientes alcanzan el 80% del total.
- **Filtros:** cliente, vendedor, ciudad, producto, estado, modalidad, IVA y conductor afectan pedidos/ventas donde corresponde. La granularidad diaria, semanal o mensual afecta las tendencias (mensual por defecto). Los rangos rápidos se convierten en fechas y se conservan en query parameters para compartir y exportar.

## Reglas operativas

- **Producción:** unidades buenas de `ProductionRecord`, según fecha, turno y producto.
- **Inventario físico:** `InventoryBalance.physical` vigente. Las consultas analíticas nunca modifican existencias ni reconstruyen históricos de saldo.
- **Comprometido:** `InventoryBalance.reserved` vigente. **Libre:** físico menos comprometido.
- **Demanda:** cantidades de líneas de pedidos en `PRODUCTION`. **Neto por fabricar:** máximo entre demanda menos inventario libre, calculado por producto.
- **Pedidos con faltante:** estimación de pedidos `PRODUCTION` con una línea cuya cantidad supera el inventario libre actual del producto. No hay un mecanismo de asignación de faltantes por pedido; consultar la tabla priorizada por producto para el faltante neto.
- **Despachos:** cantidades de líneas de pedidos `BILLING` o `INVOICED` con `Dispatch.actual_date`, agrupadas por granularidad seleccionada.
- **Ciclo promedio/mediano:** tiempo entre creación del pedido y última transición registrada a `INVOICED`, solo para pedidos actualmente facturados. No es tiempo de producción ni de transporte.
- **Antigüedad por estado:** días desde la última transición auditada al estado actual, o desde creación si no existe transición.
- **Alerta logística:** pedidos con despacho que no tienen conductor, identificación, teléfono o placa.

## Límites de los datos

- No existe entidad separada para empresa transportadora: el filtro logístico usa el conductor almacenado en `Dispatch.driver`.
- No se registran costos de producción, rentabilidad ni horas de inicio/fin de producción; no se derivan estos indicadores.
- Las fechas no disponibles en la base no se infieren. Las consultas actuales de inventario no reconstruyen saldos pasados.
- Cartera externa y aplicaciones de flete no equivalen a dinero recaudado.
- Los filtros de cliente, vendedor, ciudad, estado y transporte no alteran las existencias; el filtro de producto limita el inventario mostrado.

## Exportaciones

- Tres reportes: **Ventas y facturación**, **Inventario y plan de producción**, **Seguimiento de pedidos y entregas**. Los rankings y Pareto permanecen en Analytics. Los filtros de fecha corresponden a factura o creación del pedido, según el reporte.
- El Excel contiene hojas **Resumen**, **Detalle**, **Filtros** y **Totales**, fecha/hora local de generación y formato numérico COP para valores monetarios.
- Las hojas de inventario/plan son fotografías del saldo actual. La exportación no ejecuta movimientos y no incluye integración con SIIGO.

## Visualizaciones

- Comercial: tendencia temporal, rankings horizontales de vendedores/clientes/ciudades/productos, participación circular de vendedores y tratamiento de IVA, mezcla de estados y Pareto acumulado con referencia del 80%.
- Operaciones: comparación temporal de producción y despachos, barras comparativas de demanda/disponible/por fabricar, mezcla circular de inventario libre/comprometido, participación por turno/estado y antigüedad por estado.
- Ambos dashboards priorizan cuatro indicadores gerenciales, agrupan las métricas adicionales en una sección desplegable y separan las visualizaciones por tendencias, distribución y desempeño.
- Los filtros se mantienen en query parameters, se muestran en un panel compacto y se conservan al abrir reportes o exportar a Excel.
- Los gráficos circulares incluyen leyenda y participación porcentual. Si Chart.js no está disponible, las donas se representan con CSS y las tendencias y comparaciones conservan una visualización HTML de respaldo.
- Las gráficas sin registros muestran un estado vacío; las distribuciones cuyo total es cero no dibujan anillos sin participación.

## Seguimiento y atención
- Entrega física: fecha real y usuario de confirmación, independientes de la factura; no hay movimiento adicional de inventario. Los pedidos históricos no se marcan entregados automáticamente.
- Atraso: despacho aún pendiente cuya fecha prevista es anterior a hoy; días calendario. Los pedidos sin fecha se alertan por separado y no se consideran atrasados. No existe fecha prometida de entrega.
- Atención: promedio de días calendario entre creación y despacho efectivo, y entre creación y entrega confirmada. Cada pedido se cuenta una vez por cliente o por artículo; se excluyen fechas inconsistentes y se informa el número de observaciones.
- Pareto de clientes/artículos: ventas netas facturadas, top 10 con porcentajes sobre el total filtrado, no sobre el top 10.
- Los importes se muestran como $ 1.234,56 (COP). Los valores de Excel siguen siendo numéricos.

## Centro de reportes administrativos

- La página Reportes abre un dashboard general, con filtro de periodo, cliente, vendedor, producto y ciudad. Se muestran tres áreas y sus indicadores; el Excel general incluye indicadores por área, evolución mensual, prioridades de fabricación, estados y los filtros efectivos.
- **Gestión comercial y clientes:** facturas únicas por fecha de factura, venta neta, IVA, total, ticket medio neto, clientes facturados y concentración del primer cliente. Los rankings de clientes y productos incluyen participación individual y acumulada (Pareto), con vendedores y resumen mensual. Al filtrar por producto, se usa el valor de sus líneas y se cuenta cada factura una vez. No se calcula recaudo ni utilidad.
- **Inventario y planeación de producción:** stock actual de Principal, reservas, disponibilidad, demanda de pedidos en Para producción, faltante por artículo y cobertura de demanda. La cobertura se obtiene sumando el mínimo entre disponibilidad y demanda de cada artículo; el exceso de un artículo no cubre otro. Solo aplica el filtro de producto y no se valora el inventario a precios de venta.
- **Cumplimiento de pedidos y entregas:** pedidos por fecha de creación, pendientes de despacho, atrasos actuales, entregas confirmadas, despachos sin fecha o sin guía y tiempos de atención. La puntualidad es el porcentaje de despachos efectivos con fecha prevista válida que salieron a más tardar en esa fecha. No mide puntualidad de entrega porque no existe una fecha prometida. Los promedios se calculan sobre fechas válidas y muestran el número de observaciones.
- Cada informe presenta indicadores, gráficos y agrupaciones; el Excel agrega hojas numéricas con los indicadores y el detalle completo de las agrupaciones. Los filtros y cálculos no modifican existencias, pedidos ni facturas.
