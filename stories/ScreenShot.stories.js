// static/platform/screen-shot.mjs takes the picture of the visible page that
// the feedback form attaches. This story calls its real capture() on a button.
import * as ScreenShot from "../static/platform/screen-shot.mjs";

export default {
  title: "Admin/Captura de pantalla",
  parameters: { layout: "padded" },
};

export const Capturar = () => {
  const host = document.createElement("div");
  const out = document.createElement("p");
  const btn = document.createElement("button");
  btn.type = "button";
  btn.textContent = "Capturar esta pantalla";
  btn.addEventListener("click", async () => {
    const url = await ScreenShot.capture({ exclude: [] });
    out.textContent = url ? "Captura lista (" + url.length + " caracteres)" : "No se pudo capturar";
  });
  host.append(btn, out);
  return host;
};
