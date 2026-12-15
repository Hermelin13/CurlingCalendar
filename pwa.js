(() => {
  'use strict';

  if ('serviceWorker' in navigator) {
    window.addEventListener('load', () => {
      navigator.serviceWorker.register('./sw.js', { scope: './', updateViaCache: 'none' })
        .then(registration => registration.update().catch(() => {}))
        .catch(error => {
          console.warn('PWA service worker se nepodařilo zaregistrovat:', error);
        });
    });
  }
})();
