(() => {
  const dialogo = document.getElementById('dialogo-cuenta');
  const cuerpo = dialogo?.querySelector('[data-cuerpo-dialogo-cuenta]');
  let origen, creada = false, cargando = false;
  const cabeceras = {'X-Cuenta-Dialogo': '1'};
  function mostrar(html) {
    cuerpo.innerHTML = html;
    creada = Boolean(cuerpo.querySelector('[data-resultado="creada"]'));
    const destino = cuerpo.querySelector('[role="alert"], input:not([type="hidden"]), [data-finalizar-cuenta]');
    if (destino) { if (!destino.matches('input, a')) destino.tabIndex = -1; destino.focus(); }
  }
  function aviso(texto) {
    let estado = cuerpo.querySelector('[data-error-red]');
    if (!estado) { estado = document.createElement('p'); estado.dataset.errorRed = ''; estado.className = 'aviso'; estado.setAttribute('role', 'alert'); cuerpo.prepend(estado); }
    estado.textContent = texto;
  }
  document.addEventListener('click', async evento => {
    const abrir = evento.target.closest('[data-crear-cuenta]');
    if (abrir && dialogo && !evento.ctrlKey && !evento.metaKey && !evento.shiftKey && !evento.altKey && evento.button === 0) {
      evento.preventDefault();
      if (cargando) return;
      origen = abrir; creada = false;
      cuerpo.innerHTML = '<h2 id="titulo-dialogo-cuenta">Crear cuenta</h2><p role="status">Cargando…</p><button type="button" class="secundario" data-cerrar-cuenta>Cancelar</button>';
      dialogo.showModal(); cargando = true;
      try {
        const respuesta = await fetch(abrir.href, {headers: cabeceras, cache: 'no-store'});
        const html = await respuesta.text();
        if (!dialogo.open) return;
        if (!respuesta.ok || !html.includes('data-contenido-cuenta')) throw new Error();
        mostrar(html);
      } catch { if (dialogo.open) aviso('No se pudo cargar el formulario. Cierra el diálogo e inténtalo de nuevo.'); }
      finally { cargando = false; }
    }
    const cerrar = evento.target.closest('[data-cerrar-cuenta], [data-finalizar-cuenta]');
    if (cerrar && dialogo?.contains(cerrar)) { evento.preventDefault(); if (!cargando) dialogo.close(); }
    const copiar = evento.target.closest('[data-copiar-codigo]');
    if (copiar) {
      const contenedor = copiar.closest('[data-contenido-cuenta]');
      const codigo = contenedor.querySelector('[data-codigo-activacion]');
      const estado = contenedor.querySelector('[data-estado-copia]');
      try { await navigator.clipboard.writeText(codigo.textContent.trim()); estado.textContent = 'Código copiado.'; }
      catch {
        const seleccion = window.getSelection(), rango = document.createRange();
        rango.selectNodeContents(codigo); seleccion.removeAllRanges(); seleccion.addRange(rango);
        estado.textContent = 'Código seleccionado. Cópialo con Ctrl+C o el menú del dispositivo.';
      }
    }
  });
  dialogo?.addEventListener('cancel', evento => { if (cargando) evento.preventDefault(); });
  dialogo?.addEventListener('close', () => { cuerpo.replaceChildren(); if (creada) window.location.reload(); else origen?.focus(); });
  dialogo?.addEventListener('submit', async evento => {
    const formulario = evento.target.closest('[data-formulario-alta-cuenta]');
    if (!formulario) return;
    evento.preventDefault(); if (cargando) return;
    cargando = true;
    const boton = formulario.querySelector('button[type="submit"], button:not([type])');
    boton.disabled = true; formulario.setAttribute('aria-busy', 'true');
    try {
      const respuesta = await fetch(formulario.action, {method: 'POST', headers: cabeceras, body: new FormData(formulario), cache: 'no-store'});
      const html = await respuesta.text();
      if (![200, 201, 400, 409].includes(respuesta.status) || !html.includes('data-contenido-cuenta')) throw new Error();
      mostrar(html);
    } catch { aviso('No se pudo confirmar la operación. Consulta la ficha antes de volver a crear la cuenta.'); }
    finally { cargando = false; boton.disabled = false; formulario.removeAttribute('aria-busy'); }
  });
})();
