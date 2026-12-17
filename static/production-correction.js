(() => {
  const form = document.getElementById('production-correction');
  if (!form) return;
  const count = form.elements.quantity;
  const previous = Number(form.elements.expected_quantity.value);
  const physical = Number(form.elements.physical.value);
  const reserved = Number(form.elements.reserved.value);
  const feedback = document.getElementById('stock-feedback');
  const display = new Intl.NumberFormat('es-CO', {useGrouping: 'always'});
  function preview() {
    const units = count.valueAsNumber;
    const valid = Number.isInteger(units) && units >= 0 && units <= 2147483647;
    const change = units - previous;
    const after = physical + change;
    const available = after - reserved;
    document.getElementById('new-physical').textContent = valid ? display.format(after) : '—';
    document.getElementById('new-available').textContent = valid ? display.format(available) : '—';
    const blocked = !valid || available < 0;
    feedback.classList.toggle('negative', blocked);
    feedback.textContent = !valid ? 'Ingresa una cantidad entera desde cero.'
      : blocked ? 'No se puede guardar. La corrección afectaría unidades reservadas.'
      : change === 0 ? 'Sin cambios en el inventario.'
      : 'Cambio en inventario de ' + (change > 0 ? '+' : '') + display.format(change) + ' unidades.';
    form.querySelector('button').disabled = blocked || change === 0;
  }
  count.addEventListener('input', preview);
  window.addEventListener('pageshow', preview);
  preview();
})();
