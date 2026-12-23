/** Makes the page an app: offline start, updates, installing and opening .grd files with it. */
import { $ } from '../ui/dom.ts';

/** Only in Chromium browsers, not in the type definitions of TypeScript. */
interface InstallPrompt extends Event {
  prompt(): Promise<unknown>;
}
interface LaunchQueue {
  setConsumer(consumer: (launch: { files?: FileSystemFileHandle[] }) => void): void;
}

const standalone = () => matchMedia('(display-mode: standalone)').matches || (navigator as { standalone?: boolean }).standalone === true;

async function register(): Promise<void> {
  const registration = await navigator.serviceWorker.register('./sw.js', { updateViaCache: 'none' });
  const offer = () => {
    // without a controller this is the first visit, not an update
    if (registration.waiting && navigator.serviceWorker.controller) $('update').hidden = false;
  };
  offer();
  registration.addEventListener('updatefound', () => registration.installing?.addEventListener('statechange', offer));
  $('update-now').onclick = () => {
    // only this tab reloads, others may have unsaved changes
    navigator.serviceWorker.addEventListener('controllerchange', () => location.reload(), { once: true });
    if (registration.waiting) registration.waiting.postMessage('activate');
    else location.reload(); // already activated in another tab
  };
  // an installed app can stay open for days
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') registration.update().catch(() => {}); // offline
  });
}

function offerInstalling(): void {
  const button = $<HTMLButtonElement>('install-app');
  let prompt: InstallPrompt | undefined;
  window.addEventListener('beforeinstallprompt', (event) => {
    event.preventDefault();
    prompt = event as InstallPrompt;
    button.hidden = false;
  });
  button.onclick = () => {
    void prompt?.prompt(); // can be used only once
    button.hidden = true;
  };
  window.addEventListener('appinstalled', () => (button.hidden = true));
  // iPhone and iPad (which claims to be a Mac) can't show such a prompt
  const apple = /iPhone|iPad/.test(navigator.userAgent) || (navigator.userAgent.includes('Mac') && navigator.maxTouchPoints > 1);
  $('install-hint').hidden = !apple || standalone();
}

export function startPwa(openFile: (file: File) => unknown): void {
  offerInstalling();
  (window as { launchQueue?: LaunchQueue }).launchQueue?.setConsumer(async ({ files }) => {
    const file = await files?.[0]?.getFile();
    if (file) await openFile(file);
  });
  // not while developing: old files would stay in the browser
  if (import.meta.env.PROD && 'serviceWorker' in navigator) register().catch((error) => console.warn('No offline start:', error));
}
