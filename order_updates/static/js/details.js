import { api, errorMessage } from './api.js';
import { $, closeOnBackdrop, h, replace, toast } from './dom.js';
import { ATTENTION_STATUSES, channelName, formatDateTime, formatDay, messageStatusLabel, messageTone } from './format.js';
import { countryName, formatPhone } from './phone.js';

const RETRYABLE = ATTENTION_STATUSES;

/**
 * @param {string} label
 * @param {string} value
 * @param {string} [className]
 */
const fact = (label, value, className) => h('div', {}, h('dt', { text: label }), h('dd', { text: value, class: className }));

/**
 * @param {any} message
 * @param {Map<string, string>} labels
 * @param {(id: string) => Promise<void>} retry
 * @param {Set<string>} retrying
 */
function renderMessage(message, labels, retry, retrying) {
  const tone = messageTone(message.status);
  const requested = message.requestedChannel === 'auto' ? 'auto detect' : `${channelName(message.requestedChannel)} only`;
  const canRetry = RETRYABLE.has(message.status);
  return h(
    'li',
    { class: 'msg' },
    h('div', { class: 'msg-head' }, h('strong', { text: labels.get(message.kind) ?? message.kind }), h('span', { class: `pill ${tone}`, text: messageStatusLabel(message.status) })),
    h(
      'div',
      { class: 'msg-sub' },
      h('span', { text: message.template }),
      h('span', { text: `requested: ${requested}` }),
      message.rerouted ? h('span', { class: 'pill info', text: 'Rerouted' }) : null,
      h('span', { text: formatDateTime(message.createdAt) }),
    ),
    message.attempts.length
      ? h(
          'ol',
          { class: 'route', 'aria-label': 'Route log' },
          message.attempts.map((attempt) =>
            h('li', {}, h('span', { class: `pill ${messageTone(attempt.status)}`, text: `${channelName(attempt.channel)} ${attempt.status.toLowerCase()}` }), h('time', { datetime: attempt.at, text: formatDateTime(attempt.at) })),
          ),
        )
      : null,
    message.body ? h('div', { class: 'bubble' }, message.body, message.finalChannel ? h('small', { text: `Rendered for ${channelName(message.finalChannel)}` }) : null) : null,
    message.reason
      ? h(
          'div',
          { class: 'reason', role: 'group', 'aria-label': 'Failure reason' },
          h('span', {}, message.reason.code ? h('code', { text: message.reason.code }) : null, message.reason.code ? ' ' : null, message.reason.message),
          message.reason.fix ? h('span', { class: 'fix', text: `Fix: ${message.reason.fix}` }) : null,
        )
      : null,
    canRetry
      ? h('div', {}, h('button', { type: 'button', class: 'btn btn-ghost btn-sm', disabled: retrying.has(message.id), onclick: () => retry(message.id) }, 'Retry'))
      : null,
  );
}

/**
 * @param {Map<string, string>} labels
 * @param {(order: any) => void} onChange
 */
export function initDetails(labels, onChange) {
  const dialog = /** @type {HTMLDialogElement} */ ($('#details-dialog'));
  const title = $('#details-title');
  const body = $('#details-body');
  closeOnBackdrop(dialog);
  $('#details-close').addEventListener('click', () => dialog.close());

  /** @type {Set<string>} */
  const retrying = new Set();

  /** @param {any} order */
  function render(order) {
    title.textContent = `${order.customerName}, ${order.number}`;
    const link = `${window.location.origin}/track/${order.trackingToken}`;
    const copy = h('button', { type: 'button', class: 'btn btn-ghost btn-sm' }, 'Copy tracking link');
    copy.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(link);
        toast('Tracking link copied.');
      } catch {
        toast(`Copy failed. The link is ${link}`);
      }
    });
    const modeLabel = order.channelMode === 'auto' ? 'Auto' : `${channelName(order.channelMode)} only`;
    replace(
      body,
      h(
        'dl',
        { class: 'details' },
        fact('Status', labels.get(order.status) ?? order.status),
        fact('Channel mode', modeLabel),
        fact('Phone', `${formatPhone(order.phone)}, ${countryName(order.phone)}`, 'mono'),
        fact('Summary', order.summary),
        fact('Carrier', order.carrier),
        fact('Tracking number', order.trackingNumber ?? 'Not set', order.trackingNumber ? 'mono' : undefined),
        fact('Expected delivery', order.deliveryDate ? formatDay(order.deliveryDate) : 'Not set'),
        fact('Created', formatDateTime(order.createdAt)),
      ),
      order.optedOut ? h('p', { class: 'reason', style: 'margin-bottom: 18px' }, 'This customer opted out of texts, so later updates are not sent.') : null,
      h('div', { class: 'details-actions' }, copy),
      h('h3', { style: 'font-size: 15px; font-weight: 500', text: 'Messages, oldest first' }),
      order.messages.length
        ? h('ol', { class: 'timeline' }, order.messages.map((message) => renderMessage(message, labels, retry, retrying)))
        : h('p', { class: 'muted', style: 'margin-top: 10px', text: 'No messages have been recorded for this order yet.' }),
    );
  }

  /** @type {any} */
  let current = null;

  /** @param {string} id */
  async function retry(id) {
    retrying.add(id);
    render(current);
    try {
      current = await api(`/api/admin/messages/${encodeURIComponent(id)}/retry`, { method: 'POST' });
      onChange(current);
    } catch (error) {
      toast(errorMessage(error));
    } finally {
      retrying.delete(id);
      render(current);
    }
  }

  /** @param {{ id: string, customerName: string, number: string }} order */
  return async (order) => {
    current = null;
    title.textContent = `${order.customerName}, ${order.number}`;
    replace(body, h('p', { class: 'muted', text: 'Loading details.' }));
    dialog.showModal();
    try {
      current = await api(`/api/admin/orders/${encodeURIComponent(order.id)}`);
      render(current);
    } catch (error) {
      replace(body, h('p', { class: 'alert-error', role: 'alert', text: errorMessage(error) }));
    }
  };
}
