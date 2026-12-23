const CACHE='robotkol-v1';
const ASSETS=['/','/index.html','/app.js','/gl3d.js','/style.css','/manifest.json','/robot.mesh'];
self.addEventListener('install',e=>e.waitUntil(caches.open(CACHE).then(c=>c.addAll(ASSETS)).then(()=>self.skipWaiting())));
self.addEventListener('activate',e=>e.waitUntil(caches.keys().then(ks=>Promise.all(ks.filter(k=>k!==CACHE).map(k=>caches.delete(k)))).then(()=>self.clients.claim())));
self.addEventListener('fetch',e=>{
  if(e.request.url.includes('/ws'))return;
  e.respondWith(caches.match(e.request).then(r=>r||fetch(e.request)));
});
