// Default local development runtime config.
// On Vercel, this file is overwritten at build time by scripts/build-config.js
// using the API_BASE_URL environment variable (never hardcode prod URLs in git).
(function initAppConfig() {
  const host = window.location.hostname;
  const isLocal = host === "localhost" || host === "127.0.0.1";
  window.APP_CONFIG = {
    API_BASE_URL: isLocal ? "http://127.0.0.1:8000" : "",
    HOTEL_NAME: "The Aurelia Grand, Bengaluru",
  };
})();
