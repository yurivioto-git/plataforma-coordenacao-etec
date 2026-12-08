// Service worker mínimo: permite instalar como app. Não guarda dados de alunos em cache.
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('fetch', () => {});
