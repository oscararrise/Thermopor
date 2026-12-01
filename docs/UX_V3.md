# Thermopor ERP — arquitectura híbrida

Decisión: navegación persistente para operaciones frecuentes y utilidades menos frecuentes en la barra superior. Diseño inspirado en la arquitectura, no en copiar la interfaz de Apple.

- Lateral: inicio, comercial, producción, inventario, despachos, facturación, clientes, productos, cartera y reportes.
- Superior: contexto, búsqueda de pedidos, Gestión (otros maestros y consultas), Analítica, nuevo pedido y cuenta.
- Inicio: cuatro colas de trabajo enlazadas a su destino, pedidos recientes, acciones rápidas y faltantes reales; métricas y gráficos después.
- Navegación adaptable, selección activa, foco visible y Escape. Los datos de demostración no se alteran. Sin migraciones.
- Las reglas visuales se basan en [Apple Sidebars](https://developer.apple.com/design/human-interface-guidelines/sidebars), [Apple Toolbars](https://developer.apple.com/design/human-interface-guidelines/toolbars), [NN/g complex applications](https://www.nngroup.com/articles/complex-application-design/) y [WCAG 2.2](https://www.w3.org/TR/WCAG22/). No se declara conformidad WCAG completa sin auditoría.
