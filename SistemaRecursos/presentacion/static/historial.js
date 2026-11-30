"use strict";

document.querySelectorAll('.anclas-historial').forEach(navegacion => {
  const pestanas = [...navegacion.querySelectorAll('a[href^="#"]')];
  const paneles = pestanas.map(pestana => document.getElementById(pestana.hash.slice(1)));
  if (!pestanas.length || paneles.some(panel => !panel)) return;

  navegacion.setAttribute('role', 'tablist');
  function seleccionar(indice) {
    pestanas.forEach((pestana, posicion) => {
      const activa = posicion === indice;
      pestana.setAttribute('aria-selected', String(activa));
      pestana.tabIndex = activa ? 0 : -1;
      paneles[posicion].hidden = !activa;
    });
  }
  function seleccionarDesdeEnlace() {
    const indice = pestanas.findIndex(pestana => pestana.hash === window.location.hash);
    seleccionar(indice < 0 ? 0 : indice);
  }
  pestanas.forEach((pestana, indice) => {
    pestana.id = 'pestana-' + paneles[indice].id;
    pestana.setAttribute('role', 'tab');
    pestana.setAttribute('aria-controls', paneles[indice].id);
    paneles[indice].setAttribute('role', 'tabpanel');
    paneles[indice].setAttribute('aria-labelledby', pestana.id);
    paneles[indice].tabIndex = 0;
    pestana.addEventListener('click', evento => {
      evento.preventDefault();
      seleccionar(indice);
      window.history.replaceState(null, '', pestana.hash);
    });
    pestana.addEventListener('keydown', evento => {
      let siguiente;
      if (evento.key === 'ArrowRight') siguiente = (indice + 1) % pestanas.length;
      else if (evento.key === 'ArrowLeft') siguiente = (indice + pestanas.length - 1) % pestanas.length;
      else if (evento.key === 'Home') siguiente = 0;
      else if (evento.key === 'End') siguiente = pestanas.length - 1;
      else return;
      evento.preventDefault();
      pestanas[siguiente].focus();
      pestanas[siguiente].click();
    });
  });
  window.addEventListener('hashchange', seleccionarDesdeEnlace);
  seleccionarDesdeEnlace();
});
