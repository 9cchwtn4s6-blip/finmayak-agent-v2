const webApp = window.Telegram?.WebApp;

if (webApp) {
  window.finmayakTelegramInitData = webApp.initData || "";
  document.documentElement.classList.add("telegram-mini-app");

  try {
    webApp.ready();
    webApp.expand();
    webApp.setHeaderColor?.("#f2f0eb");
    webApp.setBackgroundColor?.("#f2f0eb");
  } catch {
    // Keep the app usable in Telegram clients with partial Mini App support.
  }

  webApp.onEvent?.("themeChanged", () => {
    document.documentElement.dataset.telegramTheme = webApp.colorScheme || "light";
  });
  document.documentElement.dataset.telegramTheme = webApp.colorScheme || "light";
}
