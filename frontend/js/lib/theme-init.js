// Apply the saved theme before first paint. External file so the CSP can
// forbid inline scripts entirely.
try {
  var savedTheme = localStorage.getItem("lockedin_theme");
  if (savedTheme === "dark" || savedTheme === "light") {
    document.documentElement.dataset.theme = savedTheme;
  }
} catch (e) {
  // Storage unavailable (private mode): fall back to the device setting.
}
