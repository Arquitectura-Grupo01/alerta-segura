/* Asistente de la guía (templates/guia.html). Elige los pasos con las mismas reglas que
   core.guia.modelo.acciones_de. Lo elegido vive solo en la memoria de esta página: no se
   envía ni se guarda. Por eso los enlaces del resultado se abren en otra pestaña.
   El JSON #guia-datos trae solo la estructura. El texto de cada acción está una vez en el
   catálogo de la consulta rápida (#accion-<id>) y el resultado copia ese nodo, sin los pasos
   de los sistemas que no tocan (data-sistema). El DOM se arma con createElement, textContent
   y cloneNode. */
(function () {
  "use strict";

  var fuente = document.getElementById("guia-datos");
  var raiz = document.querySelector("[data-asistente]");
  var consulta = document.getElementById("consulta");
  var verTodo = document.querySelector("[data-ver-todo]");
  var anuncio = document.querySelector("[data-anuncio]");
  if (!fuente || !raiz) return;

  var D = JSON.parse(fuente.textContent);
  var T = D.textos;
  var MOMENTOS = D.cuando.map(function (m) { return m[0]; });
  var estado;

  function reiniciar() {
    estado = { dispositivo: null, situacion: null, celular: null, respuestas: {}, hechas: {} };
  }

  // Crea un elemento y lo agrega a `padre`, si se indica.
  function el(etiqueta, clase, texto, padre) {
    var nodo = document.createElement(etiqueta);
    if (clase) nodo.className = clase;
    if (texto) nodo.textContent = texto;
    if (padre) padre.appendChild(nodo);
    return nodo;
  }

  function icono(id, lado, padre) {
    var ns = "http://www.w3.org/2000/svg";
    var svg = document.createElementNS(ns, "svg");
    var uso = document.createElementNS(ns, "use");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("width", lado);
    svg.setAttribute("height", lado);
    uso.setAttribute("href", "#" + id);
    svg.appendChild(uso);
    padre.appendChild(svg);
  }

  function boton(clase, texto, padre, alPulsar) {
    var nodo = el("button", clase, texto, padre);
    nodo.type = "button";
    nodo.addEventListener("click", alPulsar);
    return nodo;
  }

  function buscar(lista, id) {
    for (var i = 0; i < lista.length; i++) if (lista[i].id === id) return lista[i];
    return null;
  }

  function formato(plantilla, valores) {
    return plantilla.replace(/\{(\w+)\}/g, function (_, clave) { return valores[clave]; });
  }

  function anunciar(texto) {
    anuncio.textContent = "";
    if (texto) setTimeout(function () { anuncio.textContent = texto; }, 60);
  }

  function comparten(a, b) {
    return a.some(function (g) { return b.indexOf(g) !== -1; });
  }

  function situacion() { return buscar(D.situaciones, estado.situacion); }

  function dispositivo() { return buscar(D.dispositivos, estado.dispositivo); }

  // Un QR visto en la computadora se escaneó con el celular: se pregunta cuál.
  function pideCelular() {
    var d = dispositivo();
    return !!(situacion() && situacion().pide_celular && d && d.grupos.join() === "computadora");
  }

  // El dispositivo con el que se eligen las acciones y los pasos.
  function equipo() { return pideCelular() ? estado.celular : estado.dispositivo; }

  // Los sistemas cuyos pasos se ven; null con «otro» o «no sé», que ven todos.
  function sistemas() { return D.pasos_de[equipo()] || null; }

  // Las preguntas respondidas desde la primera, siguiendo cada respuesta, y la que falta.
  function camino(caso) {
    var pares = [];
    var vistas = {};
    var actual = caso.primera;
    while (actual && !vistas[actual]) {
      vistas[actual] = true;
      var pregunta = D.preguntas[caso.preguntas[actual]];
      var opcion = pregunta && buscar(pregunta.opciones, estado.respuestas[actual]);
      if (!opcion) return { pares: pares, falta: pregunta ? actual : null };
      pares.push({ id: actual, pregunta: pregunta, opcion: opcion });
      actual = opcion.siguiente;
    }
    return { pares: pares, falta: null };
  }

  // Las de la situación y las de cada respuesta, sin repetir. Sin pasos para todos ni para
  // los sistemas del equipo no va. Orden: momento, prioridad y orden en que se sumaron.
  function resolver(caso) {
    var ids = caso.acciones.slice();
    var gravedad = caso.gravedad;
    camino(caso).pares.forEach(function (par) {
      ids = ids.concat(par.opcion.acciones);
      if (D.gravedades.indexOf(par.opcion.gravedad) > D.gravedades.indexOf(gravedad)) {
        gravedad = par.opcion.gravedad;
      }
    });
    var permitidos = sistemas();
    var vistas = {};
    var lista = [];
    ids.forEach(function (id) {
      var accion = D.acciones[id];
      if (!accion || vistas[id]) return;
      vistas[id] = true;
      if (permitidos && !comparten(["todos"].concat(permitidos), accion.pasos)) return;
      lista.push({ id: id, accion: accion, orden: lista.length });
    });
    lista.sort(function (a, b) {
      return MOMENTOS.indexOf(a.accion.cuando) - MOMENTOS.indexOf(b.accion.cuando) ||
        a.accion.prioridad - b.accion.prioridad || a.orden - b.orden;
    });
    return { acciones: lista, gravedad: gravedad };
  }

  function siguiente() {
    if (!estado.dispositivo) return { tipo: "dispositivo" };
    if (!situacion()) return { tipo: "situacion" };
    if (pideCelular() && !estado.celular) return { tipo: "celular" };
    var falta = camino(situacion()).falta;
    return falta ? { tipo: "pregunta", id: falta } : { tipo: "resultado" };
  }

  function anterior(paso) {
    if (paso.tipo === "dispositivo") return null;
    if (paso.tipo === "situacion" || !situacion()) return { tipo: "dispositivo" };
    if (paso.tipo === "celular") return { tipo: "situacion" };
    var ids = camino(situacion()).pares.map(function (par) { return par.id; });
    var i = paso.tipo === "pregunta" ? ids.indexOf(paso.id) : -1;
    var previa = i === -1 ? ids[ids.length - 1] : ids[i - 1];
    if (previa) return { tipo: "pregunta", id: previa };
    return { tipo: pideCelular() ? "celular" : "situacion" };
  }

  function eligio(texto) { return formato(T.anuncio_eligio, { texto: texto }); }

  function avanzar(texto) { mostrar(siguiente(), eligio(texto)); }

  // Botones que avanzan; la respuesta previa queda marcada.
  function opciones(lista, padre) {
    var ul = el("ul", "guia-opciones", "", padre);
    lista.forEach(function (o) {
      var b = boton("guia-opcion", "", el("li", "", "", ul), o.elegir);
      b.setAttribute("data-opcion", o.id);
      if (o.icono) icono(o.icono, "28", b);
      var texto = el("span", "guia-opcion-texto", "", b);
      el("span", "guia-opcion-titulo", o.texto, texto);
      if (o.elegida) el("span", "guia-opcion-elegida", T.elegida, texto);
      icono("i-flecha", "22", b);
    });
  }

  function equipos(lista, actual, padre, elegir) {
    opciones(lista.map(function (d) {
      return {
        id: d.id, texto: d.nombre, elegida: d.id === actual,
        icono: "d-" + (d.id === "celular" ? "no-se" : d.id),
        elegir: function () { elegir(d); },
      };
    }), padre);
  }

  function pasoDispositivo(principal) {
    if (situacion()) el("p", "asistente-ayuda", eligio(situacion().titulo), principal);
    el("p", "asistente-ayuda", T.dispositivo_ayuda, principal);
    equipos(D.dispositivos, estado.dispositivo, principal, function (d) {
      estado.dispositivo = d.id;
      if (situacion() && !comparten(situacion().grupos, d.grupos)) {
        estado.situacion = null;
        estado.respuestas = {};
      }
      avanzar(d.nombre);
    });
    return T.dispositivo;
  }

  function pasoCelular(principal) {
    el("p", "asistente-ayuda", T.celular_ayuda, principal);
    equipos(D.celulares, estado.celular, principal, function (c) {
      estado.celular = c.id;
      avanzar(c.nombre);
    });
    return T.celular;
  }

  function pasoSituacion(principal) {
    var grupos = dispositivo().grupos;
    el("p", "asistente-ayuda", T.situacion_ayuda, principal);
    opciones(D.situaciones.filter(function (s) { return comparten(s.grupos, grupos); })
      .map(function (s) {
        return {
          id: s.id, texto: s.titulo, elegida: s.id === estado.situacion,
          elegir: function () {
            if (estado.situacion !== s.id) estado.respuestas = {};
            estado.situacion = s.id;
            avanzar(s.titulo);
          },
        };
      }), principal);
    return T.situacion;
  }

  function pasoPregunta(principal, id) {
    var pregunta = D.preguntas[situacion().preguntas[id]];
    if (pregunta.ayuda) el("p", "asistente-ayuda", pregunta.ayuda, principal);
    opciones(pregunta.opciones.map(function (o) {
      return {
        id: o.id, texto: o.texto, elegida: estado.respuestas[id] === o.id,
        elegir: function () {
          estado.respuestas[id] = o.id;
          avanzar(o.texto);
        },
      };
    }), principal);
    return pregunta.texto;
  }

  // Copia a `padre` el contenido de una sección o acción de la consulta rápida. Su título
  // pasa a ser un `nivel` y los pasos de sistemas que no tocan quedan fuera.
  function copiar(id, padre, nivel, clase) {
    var permitidos = sistemas();
    var titulo;
    [].forEach.call(document.getElementById(id).children, function (hijo) {
      var sistema = hijo.getAttribute("data-sistema");
      if (/^H[23]$/.test(hijo.tagName)) titulo = el(nivel, clase, hijo.textContent, padre);
      else if (!sistema || sistema === "todos" || !permitidos || permitidos.indexOf(sistema) !== -1) {
        padre.appendChild(hijo.cloneNode(true));
      }
    });
    return titulo;
  }

  function accionEnLista(item, ol, contar) {
    var li = el("li", "guia-accion", "", ol);
    var titulo = copiar("accion-" + item.id, li, "h4", "guia-accion-titulo");
    titulo.id = "paso-" + item.id;
    var hecha = boton("guia-hecha", T.hecha, li, function () {
      estado.hechas[item.id] = !estado.hechas[item.id];
      marcar();
      anunciar(contar());
    });
    hecha.setAttribute("aria-describedby", titulo.id);
    function marcar() {
      hecha.setAttribute("aria-pressed", String(!!estado.hechas[item.id]));
      li.classList.toggle("es-hecha", !!estado.hechas[item.id]);
    }
    marcar();
  }

  function pasoResultado(principal) {
    var r = resolver(situacion());
    var gravedad = D.gravedad[r.gravedad];
    el("p", "asistente-ayuda", gravedad.texto, principal);
    var progreso = el("p", "guia-progreso", "", principal);
    function contar() {
      var hechas = r.acciones.filter(function (a) { return estado.hechas[a.id]; }).length;
      progreso.textContent = formato(T.hechas, { n: hechas, total: r.acciones.length });
      return progreso.textContent;
    }
    contar();
    el("p", "guia-nota", T.progreso, principal);

    var numero = 1;
    D.cuando.forEach(function (momento) {
      var del = r.acciones.filter(function (a) { return a.accion.cuando === momento[0]; });
      if (!del.length) return;
      el("h3", "guia-momento", momento[1], principal);
      var ol = el("ol", "guia-acciones", "", principal);
      ol.start = numero;
      numero += del.length;
      del.forEach(function (a) { accionEnLista(a, ol, contar); });
    });
    copiar("pruebas", principal, "h3", "guia-momento");
    copiar("denunciar", principal, "h3", "guia-momento");

    [].forEach.call(principal.querySelectorAll('a[href^="https:"]'), function (a) {
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      icono("d-afuera", "16", a);
      el("span", "oculto", " " + T.otra_pestana, a);
    });
    return gravedad.titulo;
  }

  // Lo elegido, con un botón para cambiar cada cosa.
  function resumen(lateral) {
    var filas = [];
    if (dispositivo()) filas.push([T.equipo, dispositivo().nombre, { tipo: "dispositivo" }]);
    if (situacion()) {
      filas.push([T.que_paso, situacion().titulo, { tipo: "situacion" }]);
      var celular = pideCelular() && buscar(D.celulares, estado.celular);
      if (celular) filas.push([T.celular, celular.nombre, { tipo: "celular" }]);
      camino(situacion()).pares.forEach(function (par) {
        filas.push([par.pregunta.texto, par.opcion.texto, { tipo: "pregunta", id: par.id }]);
      });
    }
    el("h3", "asistente-resumen-titulo", T.resumen, lateral);
    if (!filas.length) el("p", "guia-nota", T.resumen_vacio, lateral);
    var dl = el("dl", "asistente-resumen", "", lateral);
    filas.forEach(function (fila) {
      var grupo = el("div", "", "", dl);
      el("dt", "", fila[0], grupo);
      var dd = el("dd", "", "", grupo);
      el("span", "", fila[1], dd);
      var cambiar = boton("guia-cambiar", T.cambiar, dd, function () { mostrar(fila[2], ""); });
      el("span", "oculto", " " + fila[0], cambiar);
    });
  }

  var PASOS = {
    dispositivo: pasoDispositivo, situacion: pasoSituacion, celular: pasoCelular,
    pregunta: pasoPregunta, resultado: pasoResultado,
  };

  function mostrar(paso, texto, sinFoco) {
    if (paso.tipo === "situacion" && !estado.dispositivo) paso = { tipo: "dispositivo" };
    while (raiz.firstChild) raiz.removeChild(raiz.firstChild);
    var vista = el("div", "asistente-paso asistente-" + paso.tipo, "", raiz);
    var principal = el("div", "asistente-principal", "", vista);
    var titulo = el("h2", "asistente-titulo", "", principal);
    titulo.id = "paso-titulo";
    titulo.tabIndex = -1;
    titulo.textContent = PASOS[paso.tipo](principal, paso.id);

    var botones = el("p", "asistente-botones", "", principal);
    var previo = anterior(paso);
    if (previo) boton("boton-secundario", T.volver, botones, function () { mostrar(previo, ""); });
    if (paso.tipo === "resultado") {
      boton("boton-secundario", T.imprimir, botones, function () { window.print(); });
    }
    if (estado.dispositivo) {
      boton("boton-secundario", T.de_nuevo, botones, function () {
        reiniciar();
        mostrar(siguiente(), T.anuncio_de_nuevo);
      });
    }
    resumen(el("div", "asistente-lateral", "", vista));

    anunciar(paso.tipo === "resultado" && texto ? texto + " " + T.anuncio_resultado : texto);
    if (!sinFoco) titulo.focus();
  }

  function abrirConsulta(abrir) {
    consulta.hidden = !abrir;
    verTodo.setAttribute("aria-expanded", String(abrir));
  }

  // /guia/#pague arranca con esa situación; #pruebas, #accion-… y los demás abren la consulta.
  function desdeElEnlace(evento) {
    var id;
    try { id = decodeURIComponent(location.hash.slice(1)); } catch (e) { return false; }
    if (!id || !consulta.hidden) return false;
    if (buscar(D.situaciones, id)) {
      estado.situacion = id;
      estado.respuestas = {};
      mostrar(siguiente(), "", !evento);
      return true;
    }
    var destino = document.getElementById(id);
    if (!destino || !consulta.contains(destino)) return false;
    abrirConsulta(true);
    destino.scrollIntoView();
    return true;
  }

  reiniciar();
  document.querySelector("[data-sin-js]").hidden = true;
  document.querySelector("[data-con-js]").hidden = false;
  document.querySelector("[data-alternativa]").hidden = false;
  raiz.hidden = false;
  abrirConsulta(false);
  verTodo.addEventListener("click", function () { abrirConsulta(consulta.hidden); });
  window.addEventListener("hashchange", desdeElEnlace);
  mostrar(siguiente(), "", true);
  // El navegador procesa el #fragmento después de este script y deja el foco en el documento.
  if (desdeElEnlace() && estado.situacion) {
    window.addEventListener("load", function () {
      setTimeout(function () { document.getElementById("paso-titulo").focus(); }, 50);
    });
  }
})();
