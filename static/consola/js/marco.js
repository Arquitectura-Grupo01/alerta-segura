// Marco de la consola: marca que hay JavaScript, abre el menú en pantallas chicas y
// muestra «Preparando…» en los botones que inician una descarga o un filtro.
// Sin JavaScript el menú queda visible arriba y todo sigue funcionando.
document.documentElement.classList.add("js");

document.addEventListener("DOMContentLoaded", () => {
  const menu = document.querySelector("[data-menu]");
  const abrir = document.querySelector("[data-menu-abrir]");
  if (menu && abrir) {
    const cerrar = () => {
      menu.removeAttribute("data-abierto");
      abrir.setAttribute("aria-expanded", "false");
    };
    abrir.addEventListener("click", () => {
      const abierto = menu.hasAttribute("data-abierto");
      if (abierto) {
        cerrar();
      } else {
        menu.setAttribute("data-abierto", "");
        abrir.setAttribute("aria-expanded", "true");
        const primero = menu.querySelector("a");
        if (primero) primero.focus();
      }
    });
    document.addEventListener("keydown", (evento) => {
      if (evento.key === "Escape" && menu.hasAttribute("data-abierto")) {
        cerrar();
        abrir.focus();
      }
    });
  }

  for (const formulario of document.querySelectorAll("form[data-ocupado]")) {
    formulario.addEventListener("submit", () => {
      const boton = formulario.querySelector("button[type=submit]");
      if (boton) {
        boton.setAttribute("aria-busy", "true");
        boton.dataset.texto = boton.textContent;
        boton.textContent = formulario.dataset.ocupado || "Cargando…";
      }
    });
  }

  for (const enlace of document.querySelectorAll("a[data-descarga]")) {
    enlace.addEventListener("click", () => {
      enlace.setAttribute("aria-busy", "true");
      const original = enlace.innerHTML;
      enlace.lastChild.textContent = " Preparando…";
      window.setTimeout(() => {
        enlace.removeAttribute("aria-busy");
        enlace.innerHTML = original;
      }, 4000);
    });
  }

  for (const boton of document.querySelectorAll("[data-copiar]")) {
    boton.hidden = false;
    boton.addEventListener("click", async () => {
      const origen = document.getElementById(boton.dataset.copiar);
      if (!origen || !navigator.clipboard) return;
      await navigator.clipboard.writeText(origen.textContent.trim());
      const texto = boton.querySelector("span");
      if (texto) {
        texto.textContent = "Copiada";
        window.setTimeout(() => { texto.textContent = "Copiar"; }, 2000);
      }
    });
  }

  for (const imprimir of document.querySelectorAll("[data-imprimir]")) {
    imprimir.hidden = false;
    imprimir.addEventListener("click", () => window.print());
  }
});
