/* Guía del caso (templates/guia_caso.html). El plan ya llegó completo con las reglas del
   servidor; esto solo pide, una vez, la redacción del modelo y cambia el orden de las
   explicaciones, de lo que conviene vigilar y de los pasos opcionales. Si el modelo no
   responde, tarda o está apagado, la página queda como está.
   Manda las mismas respuestas cerradas del formulario, con su token de CSRF. No guarda nada
   en el navegador, ni en cookies ni en el almacenamiento local. El DOM se arma con
   createElement y textContent. */
(function () {
  "use strict";

  var formulario = document.querySelector("[data-respuestas]");
  var zona = document.querySelector("[data-redaccion]");
  var imprimir = document.querySelector("[data-imprimir]");
  var anuncio = document.querySelector("[data-anuncio]");
  var ESPERA_MS = 15000;
  var REINTENTO_MS = 2500;
  var intentos = 0;

  if (imprimir) {
    imprimir.hidden = false;
    imprimir.addEventListener("click", function () { window.print(); });
  }
  if (!formulario || !zona || !zona.hasAttribute("data-modelo") || !window.fetch) return;

  function lista(selector, textos) {
    var ul = document.querySelector(selector);
    if (!ul || !textos || !textos.length) return;
    while (ul.firstChild) ul.removeChild(ul.firstChild);
    textos.forEach(function (texto) {
      var li = document.createElement("li");
      li.textContent = texto;
      ul.appendChild(li);
    });
  }

  // Los pasos destacados suben al principio de su lista, en el orden elegido. Los
  // obligatorios no se mueven: van en otra lista o antes que cualquier opcional.
  function destacar(ids) {
    for (var i = ids.length - 1; i >= 0; i--) {
      var paso = document.querySelector('[data-lista="despues"] [data-accion="' + ids[i] + '"]');
      if (!paso || !/^[a-z0-9-]+$/.test(ids[i])) continue;
      var ol = paso.parentNode;
      var primeroOpcional = null;
      [].forEach.call(ol.children, function (hijo) {
        if (!primeroOpcional && hijo.hasAttribute("data-opcional")) primeroOpcional = hijo;
      });
      if (primeroOpcional && primeroOpcional !== paso) ol.insertBefore(paso, primeroOpcional);
    }
  }

  function aplicar(respuesta) {
    if (respuesta.fuente !== "modelo") {
      if (respuesta.motivo === "en_curso" && intentos < 3) setTimeout(pedir, REINTENTO_MS);
      return;
    }
    lista("[data-explicaciones]", respuesta.explicaciones);
    lista("[data-vigilar]", respuesta.vigilar);
    destacar(respuesta.destacados || []);
    var fuente = zona.querySelector("[data-fuente]");
    if (fuente) fuente.hidden = false;
    if (anuncio) anuncio.textContent = fuente ? fuente.textContent : "";
  }

  function pedir() {
    intentos += 1;
    var control = window.AbortController ? new AbortController() : null;
    var reloj = control ? setTimeout(function () { control.abort(); }, ESPERA_MS) : null;
    fetch(zona.getAttribute("data-url"), {
      method: "POST",
      body: new FormData(formulario),
      credentials: "same-origin",
      headers: { "Accept": "application/json" },
      signal: control ? control.signal : undefined,
    })
      .then(function (r) { if (!r.ok) throw new Error(String(r.status)); return r.json(); })
      .then(aplicar)
      .catch(function () { /* Sin respuesta: queda la redacción de las reglas. */ })
      .then(function () { if (reloj) clearTimeout(reloj); });
  }

  pedir();
})();
