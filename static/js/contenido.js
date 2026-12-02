/* Alerta Segura, captura, QR y texto en el inicio.
   Revisa antes de enviar lo que el servidor rechazaría, muestra el esqueleto de carga
   y, si el navegador la permite, abre la cámara para tomar la foto de un QR.
   La foto se sube por el mismo formulario: no hay otra forma de enviar una imagen. */
(function () {
  "use strict";

  var MAX_BYTES = 5 * 1024 * 1024;
  var seccionCarga = document.getElementById("analizando");
  var estadoCarga = seccionCarga ? seccionCarga.querySelector("[data-dominio]") : null;
  var reducirMovimiento = window.matchMedia("(prefers-reduced-motion: reduce)");

  function avisar(form, campo, texto) {
    var mensaje = form.querySelector(".mensaje");
    mensaje.textContent = texto;
    mensaje.setAttribute("data-tipo", "error");
    campo.setAttribute("aria-invalid", "true");
    campo.focus();
  }

  function limpiar(form, campo) {
    var mensaje = form.querySelector(".mensaje");
    mensaje.textContent = "";
    mensaje.removeAttribute("data-tipo");
    campo.removeAttribute("aria-invalid");
  }

  function botones(form, desactivados) {
    var lista = form.querySelectorAll("button");
    for (var i = 0; i < lista.length; i++) lista[i].disabled = desactivados;
  }

  function mostrarCarga(form) {
    form.setAttribute("aria-busy", "true");
    botones(form, true);
    var enviar = form.querySelector("[data-enviar]");
    enviar.setAttribute("data-rotulo", enviar.textContent);
    enviar.textContent = "Analizando";
    if (!seccionCarga) return;
    document.body.classList.add("cargando");
    seccionCarga.hidden = false;
    estadoCarga.textContent = form.getAttribute("data-contenido");
    var arriba = seccionCarga.getBoundingClientRect().top;
    if (arriba > window.innerHeight * 0.55 || arriba < 0) {
      seccionCarga.scrollIntoView({
        behavior: reducirMovimiento.matches ? "auto" : "smooth",
        block: "start"
      });
    }
  }

  function ocultarCarga(form) {
    if (form.getAttribute("aria-busy") !== "true") return;
    form.removeAttribute("aria-busy");
    botones(form, false);
    var enviar = form.querySelector("[data-enviar]");
    enviar.textContent = enviar.getAttribute("data-rotulo") || enviar.textContent;
    if (seccionCarga) {
      document.body.classList.remove("cargando");
      seccionCarga.hidden = true;
    }
  }

  var formImagen = document.getElementById("form-imagen");
  var formTexto = document.getElementById("form-texto");

  if (formImagen) {
    var archivo = formImagen.querySelector("#imagen");

    formImagen.addEventListener("submit", function (evento) {
      if (formImagen.getAttribute("aria-busy") === "true") {
        evento.preventDefault();
        return;
      }
      var elegido = archivo.files && archivo.files[0];
      if (!elegido) {
        evento.preventDefault();
        avisar(formImagen, archivo, "Elige una imagen para analizar.");
        return;
      }
      if (elegido.size > MAX_BYTES) {
        evento.preventDefault();
        avisar(formImagen, archivo, "La imagen pesa más de 5 MB. Sube una captura de pantalla.");
        return;
      }
      limpiar(formImagen, archivo);
      mostrarCarga(formImagen);
    });

    archivo.addEventListener("change", function () {
      limpiar(formImagen, archivo);
    });

    prepararCamara(formImagen, archivo);
    if (archivo.getAttribute("aria-invalid") === "true") archivo.focus();
  }

  if (formTexto) {
    var texto = formTexto.querySelector("#texto");

    formTexto.addEventListener("submit", function (evento) {
      if (formTexto.getAttribute("aria-busy") === "true") {
        evento.preventDefault();
        return;
      }
      if (!texto.value.trim()) {
        evento.preventDefault();
        avisar(formTexto, texto, "Pega el texto del mensaje que recibiste.");
        return;
      }
      limpiar(formTexto, texto);
      mostrarCarga(formTexto);
    });

    texto.addEventListener("input", function () {
      if (texto.getAttribute("aria-invalid") === "true") limpiar(formTexto, texto);
    });

    if (texto.getAttribute("aria-invalid") === "true") texto.focus();
  }

  // Al volver con el botón Atrás, el navegador puede restaurar la página en estado de carga.
  window.addEventListener("pageshow", function (evento) {
    if (!evento.persisted) return;
    if (formImagen) ocultarCarga(formImagen);
    if (formTexto) ocultarCarga(formTexto);
  });

  // La cámara solo existe con HTTPS, con permiso de la persona y si el navegador deja
  // poner una foto en el campo de archivo. Si no, queda el botón para subir una imagen.
  function prepararCamara(form, archivo) {
    var abrir = form.querySelector("[data-abrir-camara]");
    var panel = form.querySelector("[data-camara]");
    if (!abrir || !panel) return;
    var puede = window.isSecureContext && navigator.mediaDevices &&
      typeof navigator.mediaDevices.getUserMedia === "function" &&
      typeof DataTransfer === "function";
    if (!puede) return;

    var video = panel.querySelector("[data-video]");
    var tomar = panel.querySelector("[data-tomar]");
    var cerrar = panel.querySelector("[data-cerrar]");
    var flujo = null;
    abrir.hidden = false;

    function apagar() {
      if (flujo) {
        flujo.getTracks().forEach(function (pista) { pista.stop(); });
        flujo = null;
      }
      video.srcObject = null;
      panel.hidden = true;
      abrir.hidden = false;
    }

    abrir.addEventListener("click", function () {
      navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" }, audio: false })
        .then(function (obtenido) {
          flujo = obtenido;
          video.srcObject = obtenido;
          panel.hidden = false;
          abrir.hidden = true;
          var reproduccion = video.play();
          if (reproduccion && reproduccion.catch) reproduccion.catch(function () {});
          tomar.focus();
        }, function () {
          avisar(form, archivo, "No pudimos usar la cámara. Revisa el permiso o sube una imagen.");
        });
    });

    tomar.addEventListener("click", function () {
      if (!video.videoWidth) return;
      var lienzo = document.createElement("canvas");
      lienzo.width = video.videoWidth;
      lienzo.height = video.videoHeight;
      lienzo.getContext("2d").drawImage(video, 0, 0);
      lienzo.toBlob(function (foto) {
        if (!foto) return;
        var lista = new DataTransfer();
        lista.items.add(new File([foto], "camara.jpg", { type: "image/jpeg" }));
        archivo.files = lista.files;
        apagar();
        if (typeof form.requestSubmit === "function") {
          form.requestSubmit();
        } else {
          form.submit();
        }
      }, "image/jpeg", 0.9);
    });

    cerrar.addEventListener("click", function () {
      apagar();
      abrir.focus();
    });

    window.addEventListener("pagehide", apagar);
  }
})();
