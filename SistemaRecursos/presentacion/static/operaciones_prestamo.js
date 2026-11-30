document.querySelectorAll('#autorizar-operacion').forEach(formulario => {
  const accion = formulario.elements.accion;
  const bloque = formulario.querySelector('[data-prestamo-autorizacion]');
  const numero = formulario.elements.id_prestamo;
  function actualizar() {
    const devolucion = accion.value === 'DEVOLUCION';
    bloque.hidden = !devolucion; numero.disabled = !devolucion; numero.required = devolucion;
  }
  accion.addEventListener('change',actualizar); actualizar();
});
document.querySelectorAll('[data-recepcion-prestamo]').forEach(formulario => {
  const casillas = [...formulario.querySelectorAll('input[name="detalles"]')];
  const guardar = formulario.querySelector('[data-registrar-recepcion]');
  const autorizacion = formulario.querySelector('[data-autorizacion-recepcion]');
  function actualizar() {
    const haySeleccion = casillas.some(campo => campo.checked);
    guardar.disabled = !haySeleccion;
    if (autorizacion) {
      autorizacion.hidden = !haySeleccion;
      autorizacion.querySelector('input').disabled = !haySeleccion;
    }
  }
  casillas.forEach(campo => campo.addEventListener('change',actualizar)); actualizar();
});
document.querySelectorAll('.menu-acciones-bien [data-abrir-dialogo]').forEach(boton => {
  const menu = boton.closest('details');
  const dialogo = document.getElementById(boton.dataset.abrirDialogo);
  boton.addEventListener('click',() => { menu.open = false; });
  dialogo?.addEventListener('close',() => menu.querySelector('summary').focus());
});
document.querySelectorAll('.prestamo-observaciones').forEach(detalle => {
  if (detalle.querySelector('textarea')?.value.trim()) detalle.open = true;
});
