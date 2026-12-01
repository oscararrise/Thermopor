# Trazabilidad inicial
Fuentes: REQUERIMIENTO PROYECTO 2026 THERMOPOR SAS.docx y versión (1), nueve páginas, capturas de referencia. El prompt maestro actualizado prevalece. No se suben capturas ni datos reales.
| Página / formulario | Campos y acciones | Modelo y tipo / validación / etapa | Implementación |
|---|---|---|---|
| 1, menú | Datos maestros, crear pedido, pedido, producción, por remisión, por facturar, pagos facturas, anulados, facturados, todos | Estados del pedido; pagos no son contabilidad interna | templates/base.html, views.orders; pagos pendientes de definición |
| 1–2, cliente y listado | NIT/cédula | Customer.identification, CharField único, conservar ceros, no editable | CustomerForm |
| 1–2, cliente | Nombre, dirección, ciudad, teléfono, persona contacto, vendedor | Customer: texto, FK City y Seller | CustomerForm; DeliveryAddress y selección de dirección desde el pedido |
| 1–2, cliente | Lista, Nuevo, Guardar, Borrar | Alta, edición, búsqueda; desactivar, no borrar | master |
| 2, producto | Código, nombre, precio sin IVA, IVA | Product: UUID, texto, Decimal 2 decimales, porcentaje 0–100 | ProductForm |
| 2, vendedor | Código, nombre, Lista/Nuevo/Guardar/Borrar | Seller: UUID, texto, usuario opcional, activo | SellerForm |
| 3, producción | Fecha, turno, producto, cantidad buena | ProductionRecord: fecha, turno 1/2, FK Product, entero positivo, único por fecha/turno/producto | record_production y production_batch |
| 3–4, pedido | Cliente, NIT histórico, dirección, ciudad, teléfono, contacto, vendedor, OC, observaciones | Order: FK y texto histórico; editable ORDER, cliente bloqueado en PRODUCTION | OrderForm, save_order, customer_defaults |
| 3–4, pedido | Fecha, consecutivo, IVA | Order.created_at automático, Sequence, includes_vat y remittance_mode separados | save_order |
| 4–6, líneas | Producto, paquetes, cantidad, precio, total | OrderItem: FK, entero >=0/ >0, Decimal, histórico; editable hasta producción | Lines, suggest_price, save_order |
| 4–6, totales | Subtotal, IVA, total | Decimal calculado servidor, no editable directamente | save_order |
| 5, reporte | Cantidad requerida, inventario, saldo a producir | Demanda en PRODUCTION, disponible = físico − reservado | stock_plan |
| 5–6, acciones | Para producción, Para despachar, Para facturar, Regresar, Anular, Lista, Nuevo, Guardar | Máquina de estados, motivo para regresar/anular | transition, order.html |
| 6, transporte | Conductor, cédula, celular, placa, fecha despacho, flete total, flete Thermopor | Dispatch: texto, fechas, Decimal no negativo, habilitado en DISPATCH; datos tardíos de conductor permitidos | save_dispatch |
| 7, remisión | Logo/membrete, CONTADO, número, fecha, cliente, NIT, dirección, ciudad, contacto, teléfono, OC, factura, productos, paquetes, cantidad, unitario, IVA, total, flete, subtotal, observaciones, transportador, celular, placa | Order + Dispatch + InvoiceReference, desde DISPATCH | remittance.html, impresión navegador; logo corporativo incorporado; templates branded/cash |
| 7, remisión | R. SISTEMA | Significado pendiente, no inventado | DECISIONS.md |
| 8, facturación | Número factura y fecha, Facturado, Formato, Regresar | InvoiceReference, número exacto único, fecha, BILLING | save_invoice, transition; regreso después de salida bloqueado |
| 8–9, cartera | Documento, remisión, saldo, valor antes IVA, flete, total a cobrar | Coincidencia exacta documento + identificación, validación manual, Decimal, FreightApplication | receivables.py / receivable_views.py |
| 9, reportes | Producción, ventas cliente/mes y vendedor, valores por estado, pedidos cliente/estado, ventas por modalidad | ORM y exportación, antes de IVA | reports.py |
| 9, perfiles | Vendedor, Producción, Ventas, Gerencia | Diferidos por prompt maestro; acceso operativo común | Django auth |

## Evidencia visual
Ambos DOCX contienen 17 recursos gráficos idénticos byte a byte; las páginas 1, 2, 4, 5, 6, 7 y 8 incluyen las capturas de referencia. Los originales y sus datos identificables no se publican. El logo incorporado es el WebP original suministrado, verificado por hash de blob Git. El menú, los formularios, las remisiones y las hojas se trazan en la tabla anterior.
