/* Conservative service worker: installability foundation only.
 *
 * It caches brand-neutral static assets (CSS, JavaScript, icons) and nothing else. It never caches an
 * API response or an HTML document, because a shared device could otherwise serve one school's
 * authenticated page to another; authenticated data must always come from the network and the server's
 * authorization. There is no background sync, no push and no offline data store in this phase.
 */
var CACHE = "zc-static-v22";
var STATIC_PREFIX = "{{ static_url }}";
var PRECACHE = [
  STATIC_PREFIX + "web/css/app.css",
  STATIC_PREFIX + "web/js/main.js",
  STATIC_PREFIX + "web/js/academics-model.js",
  STATIC_PREFIX + "web/js/academics.js",
  STATIC_PREFIX + "web/js/account-menu.js",
  STATIC_PREFIX + "web/js/activation-code.js",
  STATIC_PREFIX + "web/js/attendance-model.js",
  STATIC_PREFIX + "web/js/attendance.js",
  STATIC_PREFIX + "web/js/bootstrap.js",
  STATIC_PREFIX + "web/js/claim-model.js",
  STATIC_PREFIX + "web/js/claim.js",
  STATIC_PREFIX + "web/js/colour.js",
  STATIC_PREFIX + "web/js/dashboard.js",
  STATIC_PREFIX + "web/js/dom.js",
  STATIC_PREFIX + "web/js/errors.js",
  STATIC_PREFIX + "web/js/format.js",
  STATIC_PREFIX + "web/js/http.js",
  STATIC_PREFIX + "web/js/login.js",
  STATIC_PREFIX + "web/js/logo.js",
  STATIC_PREFIX + "web/js/mfa.js",
  STATIC_PREFIX + "web/js/navigation.js",
  STATIC_PREFIX + "web/js/onboarding-model.js",
  STATIC_PREFIX + "web/js/onboarding.js",
  STATIC_PREFIX + "web/js/people-model.js",
  STATIC_PREFIX + "web/js/people.js",
  STATIC_PREFIX + "web/js/service-worker.js",
  STATIC_PREFIX + "web/js/sessions.js",
  STATIC_PREFIX + "web/js/shell.js",
  STATIC_PREFIX + "web/js/step-up.js",
  STATIC_PREFIX + "web/js/student-card.js",
  STATIC_PREFIX + "web/icons/icon.svg",
  STATIC_PREFIX + "web/icons/maskable.svg"
];

self.addEventListener("install", function (event) {
  event.waitUntil(
    caches.open(CACHE).then(function (cache) {
      return cache.addAll(PRECACHE);
    }).then(function () {
      return self.skipWaiting();
    })
  );
});

self.addEventListener("activate", function (event) {
  event.waitUntil(
    caches.keys().then(function (keys) {
      return Promise.all(
        keys.filter(function (key) { return key !== CACHE; }).map(function (key) {
          return caches.delete(key);
        })
      );
    }).then(function () {
      return self.clients.claim();
    })
  );
});

self.addEventListener("fetch", function (event) {
  var request = event.request;
  if (request.method !== "GET") { return; }
  var url = new URL(request.url);
  if (url.origin !== self.location.origin) { return; }
  var isStatic = url.pathname.indexOf(STATIC_PREFIX) === 0 &&
    (url.pathname.endsWith(".css") || url.pathname.endsWith(".js") ||
     url.pathname.endsWith(".svg") || url.pathname.endsWith(".woff2"));
  if (!isStatic) { return; }
  event.respondWith(
    caches.match(request).then(function (cached) {
      return cached || fetch(request).then(function (response) {
        var copy = response.clone();
        caches.open(CACHE).then(function (cache) { cache.put(request, copy); });
        return response;
      });
    })
  );
});
