const datosFormulario = document.getElementById('datos-formulario');
const recuperacionFormulario = datosFormulario ? JSON.parse(datosFormulario.textContent) : null;
function esFormularioRecuperado(formulario) {
  if (!recuperacionFormulario) return false;
  const destino = new URL(formulario.getAttribute('action') || window.location.pathname, window.location.origin);
  if (destino.pathname !== recuperacionFormulario.destino) return false;
  const identificador = recuperacionFormulario.formulario;
  if (identificador && formulario.querySelector('[name="_formulario"]')?.value !== identificador) return false;
  const documento = formulario.querySelector('input[type="hidden"][name="dni"]');
  return !documento || !recuperacionFormulario.valores.dni || recuperacionFormulario.valores.dni.includes(documento.value);
}
if (recuperacionFormulario) {
  for (const formulario of document.querySelectorAll('form')) {
    if (!esFormularioRecuperado(formulario)) continue;
    for (const campo of formulario.elements) {
      if (!campo.name || campo.type === 'password' || campo.name === 'csrf_token') continue;
      // Las filas repetidas de reserva ya se recuperan en el servidor, en su orden.
      if (formulario.matches('[data-formulario-reserva]') && campo.closest('[data-linea-reserva]')) continue;
      const valores = recuperacionFormulario.valores[campo.name];
      if (campo.type === 'checkbox') campo.checked = Boolean(valores?.includes(campo.value));
      else if (campo.type === 'radio' && valores) campo.checked = valores.includes(campo.value);
      else if (valores) campo.value = valores[0];
    }
    for (let detalle = formulario.closest('details'); detalle; detalle = detalle.parentElement.closest('details')) {
      detalle.open = true;
    }
    const dialogo = formulario.closest('dialog');
    if (recuperacionFormulario.requiere_recarga) {
      for (const boton of formulario.querySelectorAll('button[type="submit"], button:not([type]), input[type="submit"]')) {
        boton.disabled = true;
      }
    }
    if (dialogo && !dialogo.open && (!recuperacionFormulario.requiere_recarga || dialogo.querySelector('.error-formulario'))) {
      dialogo.showModal();
    }
  }
}

let numeroErrorCampo = 0;
let primerCampoConError;
function mostrarErrorCampo(campo, mensaje) {
  const etiqueta = campo.closest('label');
  if (!etiqueta) return;
  let texto = etiqueta.querySelector('.error-campo');
  if (!texto && mensaje) {
    texto = document.createElement('small');
    texto.className = 'error-campo';
    texto.id = `error-formulario-${++numeroErrorCampo}`;
    etiqueta.append(texto);
    campo.setAttribute('aria-describedby', `${campo.getAttribute('aria-describedby') || ''} ${texto.id}`.trim());
  }
  if (texto) { texto.textContent = mensaje; texto.hidden = !mensaje; }
  campo.setAttribute('aria-invalid', String(Boolean(mensaje)));
}
for (const formulario of document.querySelectorAll('form')) {
  formulario.addEventListener('invalid', evento => mostrarErrorCampo(evento.target, evento.target.validationMessage), true);
  formulario.addEventListener('input', evento => {
    if (evento.target.getAttribute('aria-invalid') === 'true') {
      mostrarErrorCampo(evento.target, evento.target.validity.valid ? '' : evento.target.validationMessage);
    }
  });
  if (esFormularioRecuperado(formulario)) {
    for (const campo of formulario.elements) {
      if (recuperacionFormulario.errores[campo.name]) {
        mostrarErrorCampo(campo, recuperacionFormulario.errores[campo.name]);
        if (campo.getClientRects().length && !campo.disabled && campo.type !== 'hidden') {
          primerCampoConError ??= campo;
        }
      }
    }
  }
}
if (recuperacionFormulario) {
  const destinoError = primerCampoConError || document.querySelector('dialog[open] .error-formulario') || document.querySelector('.error-formulario');
  destinoError?.focus();
}

document.querySelectorAll('[data-fila-devolucion]').forEach(fila => {
  const seleccionar = fila.querySelector('[name="detalles"]');
  const condicion = fila.querySelector('select[name^="condicion_"]');
  const observacion = fila.querySelector('[name^="observacion_"]');
  const campoDanio = fila.querySelector('[data-evaluacion-danio]');
  const evaluacion = campoDanio?.querySelector('select');
  if (!seleccionar || !condicion || !observacion) return;
  const aviso = document.createElement('small');
  aviso.className = 'suave';
  aviso.textContent = 'Obligatoria para recibir un bien dañado.';
  observacion.closest('label').append(aviso);
  function actualizarCamposDeDevolucion() {
    fila.querySelectorAll('[data-campos-recepcion]').forEach(campos => {
      campos.hidden = !seleccionar.checked;
      campos.disabled = !seleccionar.checked;
    });
    const danado = condicion.value === 'DANADO';
    condicion.required = seleccionar.checked;
    observacion.required = seleccionar.checked && danado;
    observacion.setAttribute('aria-required', String(observacion.required));
    observacion.placeholder = condicion.value === 'DANADO' ? 'Describe el daño del bien' : 'Opcional';
    aviso.hidden = !observacion.required;
    if (evaluacion) {
      campoDanio.hidden = !seleccionar.checked || !danado;
      evaluacion.disabled = !seleccionar.checked || !danado;
      evaluacion.required = observacion.required;
    }
    if (!observacion.required && !observacion.value) mostrarErrorCampo(observacion, '');
  }
  seleccionar.addEventListener('change', actualizarCamposDeDevolucion);
  condicion.addEventListener('change', actualizarCamposDeDevolucion);
  actualizarCamposDeDevolucion();
});

document.querySelectorAll('[data-regularizacion]').forEach(formulario => {
  const tipo = formulario.elements.tipo_regularizacion;
  function actualizarCamposDeRegularizacion() {
    for (const grupo of formulario.querySelectorAll('[data-tipo-regularizacion]')) {
      const visible = grupo.dataset.tipoRegularizacion === tipo.value;
      grupo.hidden = !visible;
      for (const campo of grupo.querySelectorAll('input')) {
        campo.disabled = !visible;
        campo.required = visible && campo.hasAttribute('data-requerido');
      }
    }
  }
  tipo.addEventListener('change', actualizarCamposDeRegularizacion);
  actualizarCamposDeRegularizacion();
});

document.querySelectorAll('[data-confirmacion-danio]').forEach(campo => {
  const confirmacion = campo.querySelector('input');
  const causa = confirmacion.form.elements.causa;
  function actualizarConfirmacion() {
    const esDanio = causa.value === 'DANIO';
    campo.hidden = !esDanio;
    confirmacion.required = esDanio;
    if (causa.querySelector('[data-gravedades]')) {
      const gravedad = confirmacion.form.elements.gravedad;
      const gravedades = causa.selectedOptions[0]?.dataset.gravedades?.split(',');
      for (const opcion of gravedad.options) {
        opcion.disabled = Boolean(gravedades && opcion.value && !gravedades.includes(opcion.value));
      }
      if (gravedad.selectedOptions[0]?.disabled) gravedad.value = '';
    }
  }
  causa.addEventListener('change', actualizarConfirmacion);
  actualizarConfirmacion();
});

document.querySelectorAll('[data-ampliacion-previa]').forEach(formulario => {
  const resultado = formulario.querySelector('[data-resultado-ampliacion]');
  const indicacionInicial = resultado.textContent.trim();
  const boton = formulario.querySelector('button[type="submit"], button:not([type])');
  const formato = new Intl.DateTimeFormat('es-PE', {timeZone:'America/Lima', dateStyle:'short', timeStyle:'short'});
  let temporizador, solicitud;
  const maximo = formulario.querySelector('[data-maximo-ampliacion]');
  const propia = formulario.hasAttribute('data-solicitud-ampliacion');
  let impedimento = false;
  async function consultarCondiciones() {
    if (!maximo) return;
    const parametros = new URLSearchParams({condiciones:'1', solicitud:propia ? '1' : '0'});
    try {
      const respuesta = await fetch(`${formulario.dataset.ampliacionPrevia}?${parametros}`, {headers:{Accept:'application/json'}});
      const datos = await respuesta.json();
      impedimento = !respuesta.ok;
      maximo.textContent = respuesta.ok ? `${datos.cantidad_maxima} ${datos.unidad === 'HORAS' ? 'horas' : 'días'}` : (datos.error || 'No disponible');
      if (impedimento) { resultado.textContent = maximo.textContent; boton.disabled = true; }
    } catch {
      maximo.textContent = 'No se pudo consultar. Se validará al guardar.';
    }
  }
  async function consultarFechaPreviaDeAmpliacion() {
    solicitud?.abort();
    const cantidad = formulario.elements.cantidad.value;
    if (impedimento) { boton.disabled = true; return; }
    if (!cantidad) { resultado.textContent = indicacionInicial; boton.disabled = false; return; }
    if (!Number.isInteger(Number(cantidad)) || Number(cantidad) < 1) {
      resultado.textContent = 'Introduce un número entero mayor que cero.'; boton.disabled = true; return;
    }
    const actual = new AbortController();
    solicitud = actual;
    const parametros = new URLSearchParams({cantidad, unidad:formulario.elements.unidad.value, fecha_limite_anterior:formulario.elements.fecha_limite_anterior.value, solicitud:propia ? '1' : '0'});
    resultado.textContent = 'Consultando la nueva fecha…';
    boton.disabled = true;
    try {
      const respuesta = await fetch(`${formulario.dataset.ampliacionPrevia}?${parametros}`, {signal:actual.signal, headers:{Accept:'application/json'}});
      const datos = await respuesta.json();
      if (actual.signal.aborted || solicitud !== actual) return;
      if (!respuesta.ok) { resultado.textContent = datos.error || 'No se pudo calcular la ampliación.'; return; }
      resultado.textContent = `Nueva fecha límite de devolución estimada: ${formato.format(new Date(datos.fecha_limite_nueva))}. Se confirma al guardar.`;
      boton.disabled = impedimento;
    } catch (error) {
      if (error.name !== 'AbortError' && solicitud === actual) {
        resultado.textContent = 'No se pudo consultar la fecha. La ampliación se validará al guardar.';
        boton.disabled = impedimento;
      }
    }
  }
  function programarConsultaDeAmpliacion() { clearTimeout(temporizador); solicitud?.abort(); boton.disabled = true; temporizador = setTimeout(consultarFechaPreviaDeAmpliacion, 250); }
  formulario.elements.cantidad.addEventListener('input', programarConsultaDeAmpliacion);
  formulario.elements.unidad.addEventListener('change', programarConsultaDeAmpliacion);
  void consultarCondiciones();
  if (formulario.elements.cantidad.value) void consultarFechaPreviaDeAmpliacion();
});

const mostrarClave = document.querySelector('[data-mostrar-clave]');
document.querySelectorAll('[data-guardar-modificada]').forEach(formulario => {
  const guardar = formulario.querySelector('[data-guardar-cambios]');
  if (!guardar) return;
  if (esFormularioRecuperado(formulario)) {
    guardar.hidden = false;
    return;
  }
  const inicial = new URLSearchParams(new FormData(formulario)).toString();
  function habilitarGuardadoSiHayCambios() {
    guardar.hidden = new URLSearchParams(new FormData(formulario)).toString() === inicial;
  }
  formulario.addEventListener('input', habilitarGuardadoSiHayCambios);
  formulario.addEventListener('change', habilitarGuardadoSiHayCambios);
  habilitarGuardadoSiHayCambios();
});
document.querySelectorAll('[data-abrir-dialogo]').forEach(boton => {
  boton.addEventListener('click', () => {
    const dialogo = document.getElementById(boton.dataset.abrirDialogo);
    if (!dialogo || dialogo.open) return;
    dialogo.showModal();
    dialogo.querySelector('input:not([type="hidden"]), select, textarea')?.focus();
  });
});
document.querySelectorAll('[data-cerrar-dialogo]').forEach(boton => {
  boton.addEventListener('click', () => boton.closest('dialog')?.close());
});
document.querySelectorAll('[data-desplegar-bienes]').forEach(boton => {
  boton.addEventListener('click', () => {
    const inventario = document.getElementById(boton.dataset.desplegarBienes);
    if (!inventario) return;
    inventario.hidden = !inventario.hidden;
    boton.setAttribute('aria-expanded', String(!inventario.hidden));
  });
});
const selectorReporte = document.querySelector('[data-seleccionar-reporte]');
selectorReporte?.addEventListener('change', () => selectorReporte.form.requestSubmit());
document.querySelectorAll('[data-filtrar-al-cambiar]').forEach(selector => {
  selector.addEventListener('change', () => selector.form.requestSubmit());
});
mostrarClave?.addEventListener('change', () => {
  const clave = document.getElementById('clave');
  if (clave) clave.type = mostrarClave.checked ? 'text' : 'password';
});

const botonMenu = document.getElementById('menu-toggle');
const sombraMenu = document.getElementById('menu-sombra');
const menuPrincipal = document.getElementById('menu-principal');
const vistaMenuMovil = window.matchMedia('(max-width: 1000px)');
function ajustarVisibilidadDelMenu(abierto) {
  if (!menuPrincipal || !botonMenu || !sombraMenu) return;
  const estabaAbierto = document.body.classList.contains('menu-abierto');
  if (estabaAbierto && !abierto && vistaMenuMovil.matches) botonMenu.focus();
  document.body.classList.toggle('menu-abierto', abierto);
  botonMenu.setAttribute('aria-expanded', String(abierto));
  botonMenu.setAttribute('aria-label', abierto ? 'Cerrar menú' : 'Abrir menú');
  sombraMenu.hidden = !abierto;
  menuPrincipal.inert = vistaMenuMovil.matches && !abierto;
  if (abierto) menuPrincipal.querySelector('nav a')?.focus();
}
botonMenu?.addEventListener('click', () => ajustarVisibilidadDelMenu(!document.body.classList.contains('menu-abierto')));
sombraMenu?.addEventListener('click', () => ajustarVisibilidadDelMenu(false));
vistaMenuMovil.addEventListener('change', () => ajustarVisibilidadDelMenu(false));
ajustarVisibilidadDelMenu(false);
document.addEventListener('keydown', evento => {
  if (!document.body.classList.contains('menu-abierto')) return;
  if (evento.key === 'Escape') {
    evento.preventDefault();
    ajustarVisibilidadDelMenu(false);
  } else if (evento.key === 'Tab') {
    const enlaces = menuPrincipal.querySelectorAll('a[href], button:not([disabled])');
    const primero = enlaces[0];
    const ultimo = enlaces[enlaces.length - 1];
    if (!menuPrincipal.contains(document.activeElement) ||
        (evento.shiftKey ? document.activeElement === primero : document.activeElement === ultimo)) {
      evento.preventDefault();
      (evento.shiftKey ? ultimo : primero)?.focus();
    }
  }
});

// La selección del tipo solo cambia los campos visibles. El dominio vuelve a validarlos.
const tipoPersona = document.querySelector('[name="tipo"]');
function mostrarDatosInstitucionales() {
  document.querySelectorAll('[data-tipo]').forEach(grupo => {
    const visible = grupo.dataset.tipo === tipoPersona?.value;
    grupo.hidden = !visible;
    grupo.disabled = !visible;
  });
  const cambioTipo = document.querySelector('[data-motivo-cambio-tipo]');
  if (cambioTipo && tipoPersona) {
    const cambio = tipoPersona.value !== cambioTipo.dataset.motivoCambioTipo;
    cambioTipo.hidden = !cambio;
    const motivo = cambioTipo.querySelector('input');
    motivo.required = cambio;
    motivo.disabled = !cambio;
  }
}
tipoPersona?.addEventListener('change', mostrarDatosInstitucionales);
mostrarDatosInstitucionales();

document.querySelectorAll('[data-abrir-detalle]').forEach(enlace => {
  enlace.addEventListener('click', () => {
    const detalle = document.getElementById(enlace.dataset.abrirDetalle);
    if (detalle) detalle.open = true;
  });
});

function normalizarBusqueda(texto) {
  return texto.toLocaleLowerCase('es').normalize('NFD').replace(/[\u0300-\u036f]/g, '');
}
document.querySelectorAll('[data-filtrar-filas]').forEach(campo => {
  function filtrarFilasPorBusqueda() {
    const consulta = normalizarBusqueda(campo.value);
    document.querySelectorAll(`#${campo.dataset.filtrarFilas} [data-busqueda]`).forEach(fila => {
      fila.hidden = !normalizarBusqueda(fila.dataset.busqueda).includes(consulta);
    });
  }
  campo.addEventListener('input', filtrarFilasPorBusqueda);
  const limpiar = document.querySelector(`[data-limpiar-busqueda="${campo.dataset.filtrarFilas}"]`);
  limpiar?.addEventListener('click', () => { campo.value = ''; filtrarFilasPorBusqueda(); campo.focus(); });
});
// Confirmaciones dentro del sistema, con foco contenido y Escape para cancelar.
const confirmacionesAceptadas = new WeakSet();
document.addEventListener('submit', evento => {
  const formulario = evento.target;
  if (!formulario.matches('form[data-confirmar]')) return;
  if (confirmacionesAceptadas.has(formulario)) { confirmacionesAceptadas.delete(formulario); return; }
  evento.preventDefault();
  const origen = evento.submitter;
  const dialogo = document.createElement('dialog');
  dialogo.className = 'dialogo-recursos dialogo-confirmacion';
  dialogo.setAttribute('aria-labelledby', 'titulo-confirmacion');
  const titulo = document.createElement('h2'); titulo.id = 'titulo-confirmacion';
  titulo.textContent = formulario.dataset.confirmarTitulo || 'Confirmar acción';
  const pregunta = document.createElement('p'); pregunta.textContent = formulario.dataset.confirmar;
  const aviso = document.createElement('p'); aviso.className = 'suave'; aviso.textContent = 'Esta acción no se puede deshacer.';
  const acciones = document.createElement('div'); acciones.className = 'acciones';
  const cancelar = document.createElement('button'); cancelar.type = 'button'; cancelar.className = 'secundario'; cancelar.textContent = 'Cancelar';
  const aceptar = document.createElement('button'); aceptar.type = 'button'; aceptar.className = 'boton-peligro'; aceptar.textContent = formulario.dataset.confirmarTitulo || 'Confirmar';
  acciones.append(cancelar, aceptar); dialogo.append(titulo, pregunta, aviso, acciones); document.body.append(dialogo);
  cancelar.addEventListener('click', () => dialogo.close());
  dialogo.addEventListener('close', () => { dialogo.remove(); origen?.focus(); });
  aceptar.addEventListener('click', () => {
    aceptar.disabled = true; confirmacionesAceptadas.add(formulario); dialogo.close();
    formulario.requestSubmit(origen || undefined);
  });
  dialogo.showModal(); cancelar.focus();
});

document.querySelector('[data-cambiar-tema]')?.addEventListener('click', () => {
  const raiz = document.documentElement;
  const oscuroActual = raiz.dataset.theme
    ? raiz.dataset.theme === 'dark'
    : matchMedia('(prefers-color-scheme: dark)').matches;
  const tema = oscuroActual ? 'light' : 'dark';
  raiz.dataset.theme = tema;
  try { localStorage.setItem('tema', tema); } catch (e) { /* almacenamiento no disponible */ }
});
