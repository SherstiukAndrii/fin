/* Set the Fin viewport class before CSS is evaluated to avoid a layout flash.
   This synchronous local file respects CSP. No JavaScript -> native HTML fallback. */
document.documentElement.classList.add("fin-enhanced");
