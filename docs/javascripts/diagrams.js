// Draws each ```mermaid block on the site (mkdocs.yml renders them as <pre class="diagram">) and
// lets the reader zoom, drag and open it full screen. Material's own Mermaid support draws into a
// closed shadow root that nothing can zoom, so the site draws them here instead. On GitHub the
// same blocks are drawn by GitHub.
import mermaid from "https://cdn.jsdelivr.net/npm/mermaid@11.17.2/dist/mermaid.esm.min.mjs";

mermaid.initialize({ startOnLoad: false, securityLevel: "strict", theme: "default" });

const MAX_HEIGHT = 0.75; // of the window, before the reader opens it full screen

function button(label, text, onClick) {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "diagram__button";
  b.setAttribute("aria-label", label);
  b.title = label;
  b.textContent = text;
  b.addEventListener("click", onClick);
  return b;
}

// The height that shows the whole diagram at up to its natural size, within MAX_HEIGHT.
function fittedHeight(svg, width) {
  const box = svg.viewBox.baseVal;
  const natural = box.height * Math.min(1, width / box.width);
  const floor = box.width > 2 * box.height ? 360 : 120; // room to zoom into a wide diagram
  return Math.max(floor, Math.min(natural, window.innerHeight * MAX_HEIGHT));
}

async function draw(pre, n) {
  const source = pre.textContent;
  const { svg } = await mermaid.render(`diagram-${n}`, source);

  const figure = document.createElement("div");
  figure.className = "diagram";
  const canvas = document.createElement("div");
  canvas.className = "diagram__canvas";
  canvas.innerHTML = svg;
  const el = canvas.querySelector("svg");
  el.removeAttribute("style"); // Mermaid's max-width would stop it from filling the canvas
  el.setAttribute("width", "100%");

  const toolbar = document.createElement("div");
  toolbar.className = "diagram__toolbar";
  figure.append(toolbar, canvas);
  pre.replaceWith(figure);

  el.setAttribute("height", `${fittedHeight(el, canvas.clientWidth)}px`);
  const zoom = svgPanZoom(el, {
    zoomEnabled: true,
    mouseWheelZoomEnabled: false, // scrolling the page shouldn't zoom; full screen turns it on
    dblClickZoomEnabled: true,
    controlIconsEnabled: false,
    fit: true,
    center: true,
    zoomScaleSensitivity: 0.4,
    minZoom: 0.5,
    maxZoom: 20,
  });
  const reset = () => { zoom.resize(); zoom.fit(); zoom.center(); };

  const hint = document.createElement("span");
  hint.className = "diagram__hint";
  hint.textContent = "Drag to move. Double-click to zoom in.";
  toolbar.append(
    hint,
    button("Zoom in", "+", () => zoom.zoomIn()),
    button("Zoom out", "−", () => zoom.zoomOut()),
    button("Reset", "Reset", reset),
  );
  const fullScreen = button("Full screen", "Full screen", () =>
    document.fullscreenElement ? document.exitFullscreen() : figure.requestFullscreen());
  toolbar.append(fullScreen);

  figure.addEventListener("fullscreenchange", () => {
    const full = document.fullscreenElement === figure;
    fullScreen.textContent = full ? "Exit full screen" : "Full screen";
    full ? zoom.enableMouseWheelZoom() : zoom.disableMouseWheelZoom();
    // Wait for the new layout, so the canvas's size is the full-screen one.
    requestAnimationFrame(() => {
      el.setAttribute("height", full ? `${canvas.clientHeight}px` : `${fittedHeight(el, canvas.clientWidth)}px`);
      reset();
    });
  });
}

document.querySelectorAll("pre.diagram").forEach((pre, n) => {
  draw(pre, n).catch((error) => console.error("Couldn't draw diagram", n, error));
});
