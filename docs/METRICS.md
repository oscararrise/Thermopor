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

- Los reportes ejecutivos, comerciales, de producción, inventario, logística, throughput producción/despacho y facturación (incluido Pareto) se generan con los filtros seleccionados en la URL.
- El Excel contiene hojas **Resumen**, **Detalle**, **Filtros** y **Totales**, fecha/hora local de generación y formato numérico COP para valores monetarios.
- Las hojas de inventario/plan son fotografías del saldo actual. La exportación no ejecuta movimientos y no incluye integración con SIIGO.

## Visualizaciones

- Comercial: tendencia temporal, rankings horizontales de vendedores/clientes/ciudades/productos, participación circular de vendedores y tratamiento de IVA, mezcla de estados y Pareto acumulado con referencia del 80%.
- Operaciones: comparación temporal de producción y despachos, barras comparativas de demanda/disponible/por fabricar, mezcla circular de inventario libre/comprometido, participación por turno/estado y antigüedad por estado.
- Ambos dashboards priorizan cuatro indicadores gerenciales, agrupan las métricas adicionales en una sección desplegable y separan las visualizaciones por tendencias, distribución y desempeño.
- Los filtros se mantienen en query parameters, se muestran en un panel compacto y se conservan al abrir reportes o exportar a Excel.
- Los gráficos circulares incluyen leyenda y participación porcentual. Si Chart.js no está disponible, las donas se representan con CSS y las tendencias y comparaciones conservan una visualización HTML de respaldo.
- Las gráficas sin registros muestran un estado vacío; las distribuciones cuyo total es cero no dibujan anillos sin participación.
