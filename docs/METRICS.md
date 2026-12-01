# Indicadores
- Venta neta: suma del subtotal de líneas de pedidos FACTURADOS por fecha de factura; no incluye IVA ni flete, ni representa recaudo.
- Pedidos registrados: conteo distinto por fecha de creación; no confundir con ventas.
- Producción: unidades buenas registradas por fecha y turno.
- Físico: saldo derivado de entradas y salidas. Reservado: unidades comprometidas para despacho. Disponible: físico menos reservado.
- Demanda: suma de cantidades de pedidos PARA PRODUCCIÓN. Pendiente: max(0, demanda − disponible) por producto; se agregan faltantes por SKU, nunca compensando entre productos.
- Modalidad de impresión no es exención tributaria.
- Filtros comerciales no cambian los saldos físicos actuales. Los reportes de inventario no reconstruyen fechas pasadas.
