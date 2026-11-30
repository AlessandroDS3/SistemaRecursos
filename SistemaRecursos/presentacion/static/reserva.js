const registroReserva = document.querySelector('[data-formulario-reserva]');
if (registroReserva) {
  const lineas = registroReserva.querySelector('[data-lineas-reserva]');
  const plantilla = registroReserva.querySelector('[data-plantilla-recurso]');
  const participantes = registroReserva.querySelector('[data-participantes-reserva]');
  const normalizar = texto => texto.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLocaleLowerCase('es');
  let numeroSelector = 0;

  function actualizar() {
    const filas = [...lineas.querySelectorAll('[data-linea-reserva]')];
    for (const fila of filas) {
      const recurso = fila.querySelector('[data-condiciones-reserva]');
      const texto = fila.querySelector('[data-texto-condiciones-reserva]');
      texto.textContent = recurso.value ? `ID recurso: ${recurso.value} · ${recurso.selectedOptions[0]?.dataset.condiciones || ''}` : '';
      texto.hidden = !texto.textContent;
      fila.querySelector('[data-quitar-recurso]').hidden = filas.length === 1;
    }
    const cantidad = filas.reduce((total, fila) => total + Math.max(0, Number(fila.querySelector('[name="cantidad"]').value) || 0), 0);
    registroReserva.querySelector('[data-cantidad-reserva]').textContent = `${cantidad} ${cantidad === 1 ? 'bien solicitado' : 'bienes solicitados'}`;
  }

  function configurarSelector(fila) {
    const select = fila.querySelector('[data-condiciones-reserva]');
    const buscador = fila.querySelector('[data-buscador-recurso]');
    const entrada = buscador.querySelector('input');
    const opciones = buscador.querySelector('[role="listbox"]');
    const identificador = `selector-recurso-reserva-${++numeroSelector}`;
    opciones.id = identificador;
    entrada.setAttribute('aria-controls', identificador);
    entrada.required = true;
    entrada.value = select.value ? select.selectedOptions[0].textContent.trim() : '';
    entrada.setCustomValidity(select.value ? '' : 'Selecciona un recurso de la lista.');
    select.required = false;
    select.hidden = true;
    buscador.hidden = false;
    let activo = -1;
    let visibles = [];
    function cerrar() {
      opciones.hidden = true;
      entrada.setAttribute('aria-expanded', 'false');
      entrada.removeAttribute('aria-activedescendant');
    }
    function elegir(opcion) {
      select.value = opcion.value;
      entrada.value = opcion.textContent.trim();
      entrada.setCustomValidity('');
      actualizar(); cerrar(); entrada.focus(); cerrar();
    }
    function mostrar(busqueda = '') {
      opciones.replaceChildren(); activo = -1; visibles = [];
      entrada.removeAttribute('aria-activedescendant');
      for (const opcion of select.options) {
        if (!opcion.value || !normalizar(`${opcion.textContent} ${opcion.value}`).includes(normalizar(busqueda))) continue;
        const boton = document.createElement('button');
        boton.type = 'button'; boton.tabIndex = -1; boton.setAttribute('role','option');
        boton.id = `${identificador}-${opcion.value}`;
        boton.setAttribute('aria-selected', String(select.value === opcion.value));
        boton.textContent = opcion.textContent.trim();
        if (opcion.disabled) { boton.disabled = true; boton.textContent += ' · Sin política de préstamo aplicable'; }
        boton.addEventListener('mousedown', evento => evento.preventDefault());
        boton.addEventListener('click', () => elegir(opcion));
        opciones.append(boton);
        if (!opcion.disabled) visibles.push({boton, opcion});
      }
      if (!opciones.children.length) {
        const mensaje = document.createElement('span'); mensaje.textContent = 'No se encontraron recursos.'; opciones.append(mensaje);
      }
      opciones.hidden = false; entrada.setAttribute('aria-expanded','true');
    }
    entrada.addEventListener('focus', () => { mostrar(); entrada.select(); });
    entrada.addEventListener('click', () => { if (opciones.hidden) mostrar(); });
    entrada.addEventListener('input', () => {
      select.value = ''; entrada.setCustomValidity('Selecciona un recurso de la lista.');
      actualizar(); mostrar(entrada.value);
    });
    entrada.addEventListener('keydown', evento => {
      if (evento.key === 'Escape') { cerrar(); evento.preventDefault(); }
      if (evento.key === 'ArrowDown' || evento.key === 'ArrowUp') {
        evento.preventDefault(); if (opciones.hidden) mostrar();
        if (!visibles.length) return;
        activo = activo < 0 ? (evento.key === 'ArrowDown' ? 0 : visibles.length - 1) : (activo + (evento.key === 'ArrowDown' ? 1 : -1) + visibles.length) % visibles.length;
        for (const [indice, item] of visibles.entries()) item.boton.classList.toggle('opcion-activa', indice === activo);
        entrada.setAttribute('aria-activedescendant', visibles[activo].boton.id);
        visibles[activo].boton.scrollIntoView({block:'nearest'});
      }
      if (evento.key === 'Enter' && !opciones.hidden) {
        evento.preventDefault(); if (visibles.length) elegir(visibles[Math.max(0, activo)].opcion);
      }
      if (evento.key === 'Tab') cerrar();
    });
    buscador.addEventListener('focusout', evento => { if (!buscador.contains(evento.relatedTarget)) cerrar(); });
    return entrada;
  }

  function mostrarParticipantes() {
    const grupal = registroReserva.elements.tipo_reserva.value === 'GRUPAL';
    participantes.hidden = !grupal;
    registroReserva.elements.participantes.disabled = !grupal;
    registroReserva.elements.participantes.required = grupal;
  }
  lineas.querySelectorAll('[data-linea-reserva]').forEach(configurarSelector);
  registroReserva.querySelector('[data-agregar-recurso]').addEventListener('click', () => {
    const fila = plantilla.content.firstElementChild.cloneNode(true);
    lineas.append(fila); const entrada = configurarSelector(fila); actualizar(); entrada.focus();
  });
  lineas.addEventListener('click', evento => {
    const boton = evento.target.closest('[data-quitar-recurso]');
    if (boton && lineas.children.length > 1) { boton.closest('[data-linea-reserva]').remove(); actualizar(); }
  });
  lineas.addEventListener('input', actualizar);
  registroReserva.elements.tipo_reserva.addEventListener('change', mostrarParticipantes);
  actualizar(); mostrarParticipantes();
}
