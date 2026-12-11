// Using one channel per mounted workspace also prevents a tab receiving its own commit notification.
let channel: BroadcastChannel | null = null;
export function listenForBookChanges(refresh: () => void) {
  if (typeof BroadcastChannel === 'undefined') return () => {};
  const current = new BroadcastChannel('tracker.book.changed');
  channel = current;
  current.onmessage = (e) => {
    if (e.data === 'updated' && document.visibilityState !== 'hidden') refresh();
  };
  return () => {
    current.close();
    if (channel === current) channel = null;
  };
}
export function notifyBookChange() {
  if (typeof BroadcastChannel === 'undefined') return;
  // Settings can save without a financial workspace mounted in the publishing tab.
  const active = channel ?? new BroadcastChannel('tracker.book.changed');
  active.postMessage('updated');
  if (!channel) active.close();
}
