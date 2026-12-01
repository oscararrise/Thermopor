# Cartera — estructura observada
- Exportación SIIGO: una hoja Sheet1, 317 filas de dimensión usada, 16 columnas. Encabezados: Identificación, Cliente, Sucursal, Documento, Fecha vencimiento, Centro de costo, Cobrador, Vendedor, Ciudad, Vencido 1 a 30, Vencido 31 a 60, Vencido 61 a 90, Vencido más de 91, Saldo por vencer, Saldo a favor, Total cartera.
- Cartera complementada histórica: enero a noviembre y Hoja2. Enero–marzo: 11 columnas con FACTURA y FACTURA REMISION separadas. Abril: 10 columnas. Mayo: 10 columnas en orden diferente. Junio–noviembre: 9 columnas, incluyendo Documento, Remision, valor antes de IVA, Total cartera, Flete, VALOR TOTAL A PAGAR. Hoja2 auxiliar requiere revisión.
- No se presume que las hojas mensuales sean documentos distintos. No se importa historial real automáticamente.
- El flujo inicial admite solo exportación original SIIGO de una hoja. Requiere confirmar manualmente cada descuento, no aplica a documentos duplicados, sin identificación exacta, saldo no positivo, flete superior al saldo o ya exportado.
- Una exportación no equivale a pago o aplicación contable. El bloqueo de reexportación es provisional y requiere política de reversión/seguimiento aprobada.
- No se guardan originales; se guarda digest, usuario, fecha e incidencias. No incluir datos reales en GitHub.

## Inspección de registros (sin datos identificables)
La exportación original tiene encabezado en fila 7, 309 filas no vacías después del encabezado (incluye posibles totales), 1 sin documento, 2 claves de documento repetidas y 0 fórmulas.
| Hoja | Filas no vacías tras encabezado | Documento ausente (celda vacía) | Fórmulas |
|---|---:|---:|---:|
| ENERO | 77 | 40 | 74 |
| FEBRERO | 77 | 41 | 79 |
| MARZO | 115 | 71 | 98 |
| ABRIL | 133 | 72 | 138 |
| MAYO | 125 | 1 | 124 |
| JUNIO | 143 | 67 | 143 |
| JULIO | 109 | 52 | 109 |
| AGOSTO | 106 | 55 | 106 |
| SEPT | 112 | 51 | 111 |
| OCT | 118 | 65 | 118 |
| NOV | 84 | 41 | 83 |
La cuenta de celdas ausentes en MAYO no distingue valores de fórmula ni textos vacíos. Estos números no representan clientes o facturas únicas. Las filas sin documento requieren conciliación histórica manual con evidencia adicional.
