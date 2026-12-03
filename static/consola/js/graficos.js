// Globo con la cifra al pasar el mouse por un gráfico. Solo agrega comodidad: cada barra
// ya tiene su <title> y cada gráfico su tabla de datos.
document.addEventListener("DOMContentLoaded", () => {
  for (const grafico of document.querySelectorAll("[data-grafico]")) {
    const globo = document.createElement("div");
    globo.className = "globo";
    globo.hidden = true;
    globo.setAttribute("aria-hidden", "true");
    grafico.appendChild(globo);
    grafico.addEventListener("pointermove", (evento) => {
      const zona = evento.target.closest("[data-globo]");
      if (!zona) {
        globo.hidden = true;
        return;
      }
      globo.textContent = zona.getAttribute("data-globo");
      globo.hidden = false;
      const caja = grafico.getBoundingClientRect();
      const x = Math.min(evento.clientX - caja.left + 12, caja.width - globo.offsetWidth - 4);
      globo.style.left = `${Math.max(0, x)}px`;
      globo.style.top = `${evento.clientY - caja.top + 14}px`;
    });
    grafico.addEventListener("pointerleave", () => { globo.hidden = true; });
  }
});
