var CACHE_NAME = 'hanazar-2048-v2.8.0';
var VERSION = '?v=2.8.0';
var scripts = ['bind_polyfill', 'classlist_polyfill', 'animframe_polyfill',
  'keyboard_input_manager', 'html_actuator', 'grid', 'tile', 'local_storage_manager',
  'achievements', 'stats_manager', 'daily_challenge', 'grid_sizer', 'ai_player',
  'game_manager', 'game_ui', 'application', 'bootstrap'];
var urlsToCache = ['./', './index.html', './404.html', './manifest.json', './favicon.ico',
  './apple-touch-icon.png', './apple-touch-icon-precomposed.png', './meta/apple-touch-icon.png',
  './meta/icon-192.png', './meta/icon-512.png', './style/main.css' + VERSION,
  './style/fonts/clear-sans.css'];
scripts.forEach(function (name) { urlsToCache.push('./js/' + name + '.js' + VERSION); });
['Light', 'Regular', 'Bold'].forEach(function (weight) {
  ['eot', 'woff', 'svg'].forEach(function (format) {
    urlsToCache.push('./style/fonts/ClearSans-' + weight + '-webfont.' + format);
  });
});

self.addEventListener('install', function (event) {
  event.waitUntil(caches.open(CACHE_NAME).then(function (cache) {
    return cache.addAll(urlsToCache.map(function (url) { return new Request(url, { cache: 'reload' }); }));
  }).then(function () { return self.skipWaiting(); }));
});

self.addEventListener('activate', function (event) {
  event.waitUntil(caches.keys().then(function (names) {
    return Promise.all(names.filter(function (name) {
      return name.indexOf('hanazar-2048-') === 0 && name !== CACHE_NAME;
    }).map(function (name) { return caches.delete(name); }));
  }).then(function () { return self.clients.claim(); }));
});

self.addEventListener('fetch', function (event) {
  var request = event.request;
  var url = new URL(request.url);
  var root = new URL(self.registration.scope);
  if (request.method !== 'GET' || url.origin !== root.origin || !/^https?:$/.test(url.protocol)) return;
  if (request.mode === 'navigate') {
    event.respondWith(fetch(request, { cache: 'no-cache' }).then(function (response) {
      if (response.ok) return response;
      if (response.status !== 404 && response.status < 500) return response;
      return fallback();
    }).catch(fallback));
    return;
  }
  event.respondWith(caches.open(CACHE_NAME).then(function (cache) {
    return cache.match(request).then(function (cached) {
      return cached || fetch(request);
    });
  }).catch(function () { return new Response('Offline resource unavailable', { status: 504 }); }));

  function fallback() {
    if (url.pathname !== root.pathname && url.pathname !== root.pathname + 'index.html') {
      root.search = url.search;
      return Response.redirect(root.href, 302);
    }
    return caches.open(CACHE_NAME).then(function (cache) { return cache.match(new URL('index.html', root).href); });
  }
});
