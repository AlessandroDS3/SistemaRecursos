(() => {
  const dialogo = document.getElementById('edicion-inventario');
  const cuerpo = dialogo?.querySelector('[data-cuerpo-inventario]');
  let ocupado = false, origen;
  const cabeceras = {'X-Inventario-Dialogo': '1'};
  function preparar(contenedor) {
    contenedor.querySelectorAll('[data-primer-bien]').forEach(opcion => {
      const campos = opcion.form.querySelector('[data-campos-primer-bien]');
      campos.hidden = !opcion.checked; campos.disabled = !opcion.checked;
      campos.querySelector('[name="codigo_inventario"]').required = opcion.checked;
    });
    const hoy = new Intl.DateTimeFormat('sv-SE', {timeZone: 'America/Lima'}).format(new Date());
    contenedor.querySelectorAll('input[name="fecha_adquisicion"]').forEach(campo => { campo.max = hoy; });
  }
  function presentar(html) {
    cuerpo.innerHTML = html; preparar(cuerpo);
    if (cuerpo.querySelector('[role="alert"] [data-editar-inventario]')) cuerpo.querySelectorAll('button[type="submit"],button:not([type])').forEach(boton => { boton.disabled = true; });
    const foco = cuerpo.querySelector('[role="alert"],input:not([type="hidden"]),button');
    if (foco) { if (foco.matches('[role="alert"]')) foco.tabIndex = -1; foco.focus(); }
  }
  function aviso(mensaje) {
    let elemento = cuerpo.querySelector('[data-error-inventario]');
    if (!elemento) { elemento = document.createElement('p'); elemento.dataset.errorInventario = ''; elemento.setAttribute('role','alert'); elemento.className = 'aviso'; cuerpo.prepend(elemento); }
    elemento.textContent = mensaje;
  }
  preparar(document);
  document.addEventListener('change', evento => { if (evento.target.matches('[data-primer-bien]')) preparar(evento.target.form); });
  document.addEventListener('click', evento => {
    const accion = evento.target.closest('[data-accion-bien]');
    if (accion) {
      document.querySelector('#cambiar-estado [name="estado"]').value = accion.dataset.accionBien;
      document.getElementById('titulo-operacion-bien').textContent = accion.textContent.trim();
    }
  }, true);
  document.addEventListener('click', async evento => {
    const desplegar = evento.target.closest('[data-desplegar-bienes]');
    if (desplegar) {
      const url = new URL(window.location.href);
      if (desplegar.getAttribute('aria-expanded') === 'true') url.searchParams.set('desplegar', desplegar.dataset.desplegarBienes.replace('bienes-recurso-',''));
      else url.searchParams.delete('desplegar');
      window.history.replaceState(null,'',url);
    }
    const enlace = evento.target.closest('[data-editar-inventario]');
    if (enlace && dialogo && evento.button === 0 && !evento.ctrlKey && !evento.metaKey && !evento.shiftKey && !evento.altKey) {
      evento.preventDefault(); if (ocupado) return;
      const url = new URL(enlace.href);
      if (window.location.pathname === '/recursos/administracion') {
        const retorno = new URL(window.location.href);
        if (enlace.dataset.recurso) retorno.searchParams.set('desplegar',enlace.dataset.recurso);
        url.searchParams.set('retorno',retorno.pathname+retorno.search);
        url.searchParams.set('volver','administracion');
      } else if (dialogo.open) {
        const retorno = cuerpo.querySelector('[name="retorno"]')?.value;
        if (retorno) url.searchParams.set('retorno',retorno);
      }
      if (!dialogo.open) {
        origen = enlace;
        cuerpo.innerHTML = '<h2 id="titulo-edicion-inventario">Editar datos</h2><p role="status">Cargando…</p><button type="button" class="secundario" data-cerrar-inventario>Cancelar</button>';
        dialogo.showModal();
      }
      ocupado = true;
      try {
        const respuesta = await fetch(url,{headers:cabeceras,cache:'no-store'});
        const html = await respuesta.text();
        if (!respuesta.ok || !html.includes('data-fragmento-inventario')) throw new Error();
        if (dialogo.open) presentar(html);
      } catch { aviso('No se pudo cargar el formulario. Cierra el diálogo e inténtalo de nuevo.'); }
      finally { ocupado = false; }
    }
    const cerrar = evento.target.closest('[data-cerrar-inventario], [data-cerrar-dialogo]');
    if (cerrar && dialogo?.contains(cerrar)) { evento.preventDefault(); if (!ocupado) dialogo.close(); }
  });
  dialogo?.addEventListener('cancel', evento => { if (ocupado) evento.preventDefault(); });
  dialogo?.addEventListener('close', () => { cuerpo.replaceChildren(); origen?.focus(); });
  dialogo?.addEventListener('submit', async evento => {
    const formulario = evento.target;
    if (!formulario.matches('form')) return;
    evento.preventDefault(); if (ocupado) return;
    ocupado = true;
    const boton = evento.submitter;
    if (boton) boton.disabled = true;
    formulario.setAttribute('aria-busy','true');
    try {
      const respuesta = await fetch(formulario.action,{method:'POST',headers:cabeceras,body:new FormData(formulario),cache:'no-store'});
      if (respuesta.redirected) { window.location.assign(respuesta.url); return; }
      const html = await respuesta.text();
      if (![400,409].includes(respuesta.status) || !html.includes('data-fragmento-inventario')) throw new Error();
      presentar(html);
    } catch { aviso('No se pudo confirmar el guardado. Revisa los datos actuales antes de volver a intentarlo.'); }
    finally { ocupado = false; if (boton) boton.disabled = false; formulario.removeAttribute('aria-busy'); }
  });
})();
