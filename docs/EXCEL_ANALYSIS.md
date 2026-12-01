# Cartera — estructura observada
- Exportación SIIGO: una hoja Sheet1, 317 filas de dimensión usada, 16 columnas. Encabezados: Identificación, Cliente, Sucursal, Documento, Fecha vencimiento, Centro de costo, Cobrador, Vendedor, Ciudad, Vencido 1 a 30, Vencido 31 a 60, Vencido 61 a 90, Vencido más de 91, Saldo por vencer, Saldo a favor, Total cartera.
- Cartera complementada histórica: enero a noviembre y Hoja2. Enero–marzo: 11 columnas con FACTURA y FACTURA REMISION separadas. Abril: 10 columnas. Mayo: 10 columnas en orden diferente. Junio–noviembre: 9 columnas, incluyendo Documento, Remision, valor antes de IVA, Total cartera, Flete, VALOR TOTAL A PAGAR. Hoja2 auxiliar requiere revisión.
- No se presume que las hojas mensuales sean documentos distintos. No se importa historial real automáticamente.
- El flujo inicial admite solo exportación original SIIGO de una hoja. Requiere confirmar manualmente cada descuento, no aplica a documentos duplicados, sin identificación exacta, saldo no positivo, flete superior al saldo o ya exportado.
- Una exportación no equivale a pago o aplicación contable. El bloqueo de reexportación es provisional y requiere política de reversión/seguimiento aprobada.
- No se guardan originales; se guarda digest, usuario, fecha e incidencias. No incluir datos reales en GitHub.
