const CHANNELS = { sms: 'SMS', whatsapp: 'WhatsApp', rcs: 'RCS', mms: 'MMS', auto: 'Auto', sent: 'Auto' };

const STATUS_LABELS = {
  pending: 'Pending',
  queued: 'Queued',
  scheduled: 'Scheduled',
  routed: 'Routed',
  sent: 'Sent',
  delivered: 'Delivered',
  read: 'Read',
  failed: 'Failed',
  blocked: 'Blocked',
  filtered: 'Filtered',
  cancelled: 'Cancelled',
  error: 'Error',
};

export const ATTENTION_STATUSES = new Set(['failed', 'blocked', 'filtered', 'error']);

/** @type {Record<string, { status: string, label: string }>} */
export const NEXT_STATUS = {
  confirmed: { status: 'shipped', label: 'Mark shipped' },
  ready_for_pickup: { status: 'delivered', label: 'Delivered' },
  shipped: { status: 'out_for_delivery', label: 'Out for delivery' },
  out_for_delivery: { status: 'delivered', label: 'Delivered' },
};

/**
 * @param {string} channel
 * @returns {string}
 */
export function channelName(channel) {
  return /** @type {Record<string, string>} */ (CHANNELS)[channel] ?? channel;
}

/**
 * @param {string} status
 * @returns {string}
 */
export function messageStatusLabel(status) {
  return /** @type {Record<string, string>} */ (STATUS_LABELS)[status] ?? status;
}

/**
 * @param {string} status
 * @returns {'good' | 'bad' | 'info' | ''}
 */
export function messageTone(status) {
  if (status === 'delivered' || status === 'read') return 'good';
  if (ATTENTION_STATUSES.has(status)) return 'bad';
  if (status === 'cancelled') return '';
  return 'info';
}

/**
 * @param {string} iso
 * @returns {string}
 */
export function formatDateTime(iso) {
  return new Date(iso).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
}

/**
 * @param {string} iso
 * @returns {string}
 */
export function formatTime(iso) {
  return new Date(iso).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit', second: '2-digit' });
}

/**
 * Formats a YYYY-MM-DD date without shifting it across time zones.
 * @param {string} value
 * @returns {string}
 */
export function formatDay(value) {
  const [year, month, day] = value.split('-').map(Number);
  return new Date(year, month - 1, day).toLocaleDateString(undefined, { weekday: 'long', month: 'long', day: 'numeric' });
}

/**
 * @param {string} text
 * @returns {string}
 */
export function firstName(text) {
  return text.trim().split(/\s+/)[0] ?? '';
}
