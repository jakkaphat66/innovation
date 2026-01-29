// Service Worker for Notifications
self.addEventListener('install', (event) => {
    self.skipWaiting();
});

self.addEventListener('activate', (event) => {
    event.waitUntil(self.clients.claim());
});

self.addEventListener('push', (event) => {
    const data = event.data ? event.data.json() : {};
    const title = data.title || '🚨 แจ้งเตือนอันตราย';
    const options = {
        body: data.body || 'ตรวจพบสถานะอันตราย กรุณาตรวจสอบทันที',
        icon: data.icon || 'https://cdn-icons-png.flaticon.com/512/564/564619.png',
        badge: data.badge || 'https://cdn-icons-png.flaticon.com/512/564/564619.png',
        vibrate: [200, 100, 200, 100, 200, 100, 200],
        data: {
            dateOfArrival: Date.now(),
            primaryKey: 1
        }
    };
    event.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener('notificationclick', (event) => {
    event.notification.close();
    event.waitUntil(
        clients.matchAll({ type: 'window' }).then((clientList) => {
            if (clients.openWindow) {
                return clients.openWindow('/');
            }
        })
    );
});