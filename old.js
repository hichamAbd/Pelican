// Until version 3 this page set up the iPhone for the Windows program: forget what it left in the browser.
navigator.serviceWorker?.getRegistration().then((r) => r?.unregister());
self.caches?.delete('pelican-profile');
