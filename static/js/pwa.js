/* Alerta Segura: registra el service worker mínimo para que la app se pueda instalar.
   El service worker no guarda nada. Sin soporte del navegador, el sitio funciona igual. */
(function () {
  "use strict";
  if (!("serviceWorker" in navigator)) return;
  window.addEventListener("load", function () {
    navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(function () {});
  });
})();
