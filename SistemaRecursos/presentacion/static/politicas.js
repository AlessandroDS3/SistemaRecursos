document.querySelectorAll('[data-plazo-reserva]').forEach(grupo => {
  const cantidad = grupo.querySelector('input[type="number"]');
  const unidad = grupo.querySelector('select');
  function ajustarLimite() {
    cantidad.max = unidad.value === 'HORAS' ? '720' : '30';
    cantidad.title = `Máximo: ${cantidad.max} ${unidad.value === 'HORAS' ? 'horas' : 'días'}.`;
  }
  unidad.addEventListener('change', ajustarLimite);
  ajustarLimite();
});
document.querySelectorAll('.buscador-politicas').forEach(buscador => {
  const campo = buscador.querySelector('input[type="search"]');
  const limpiar = buscador.querySelector('[data-limpiar-busqueda]');
  const actualizar = () => { limpiar.hidden = !campo.value; };
  campo.addEventListener('input', actualizar);
  limpiar.addEventListener('click', actualizar);
  actualizar();
});
