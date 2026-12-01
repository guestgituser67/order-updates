import { avatar } from './avatar.js';
import { h, replace, rollButton } from './dom.js';
import { ATTENTION_STATUSES, messageStatusLabel, NEXT_STATUS } from './format.js';
import { formatPhone } from './phone.js';

/**
 * @typedef {{ kind: string, label: string }} Kind
 * @typedef {{ id: string, orderId: string, kind: string, template: string, requestedChannel: string, status: string, finalChannel: string | null, rerouted: boolean, attempts: { channel: string, status: string, at: string, reason: string | null }[], body: string | null, reason: { code: string | null, message: string, fix: string | null } | null, createdAt: string, updatedAt: string }} Message
 * @typedef {{ id: string, number: string, customerName: string, phone: string, summary: string, carrier: string, trackingNumber: string | null, deliveryDate: string | null, status: string, channelMode: string, trackingToken: string, optedOut: boolean, createdAt: string, updatedAt: string, latest: Message | null }} Order
 */

export const TABS = [
  { id: 'all', label: 'All', match: () => true },
  { id: 'open', label: 'Open', match: (/** @type {Order} */ o) => o.status !== 'delivered' },
  { id: 'transit', label: 'In transit', match: (/** @type {Order} */ o) => o.status === 'shipped' || o.status === 'out_for_delivery' },
  { id: 'delivered', label: 'Delivered', match: (/** @type {Order} */ o) => o.status === 'delivered' },
  { id: 'attention', label: 'Needs attention', match: (/** @type {Order} */ o) => needsAttention(o) },
];

/**
 * @param {Order} order
 * @returns {boolean}
 */
export function needsAttention(order) {
  return order.latest !== null && ATTENTION_STATUSES.has(order.latest.status);
}

const EMPTY = {
  all: ['No orders yet', 'Create an order and its confirmation text goes out right away.'],
  open: ['No open orders', 'Every order has been delivered.'],
  transit: ['Nothing is in transit', 'Orders appear here after they are marked shipped.'],
  delivered: ['No delivered orders yet', 'Orders appear here once they are marked delivered.'],
  attention: ['Nothing needs attention', 'Every latest update was sent or delivered.'],
};

/**
 * @typedef {{ labels: Map<string, string>, pending: Set<string>, onAdvance: (order: Order, status: string) => void, onDetails: (order: Order) => void }} Context
 */

/**
 * @param {Order} order
 */
function renderRoute(order) {
  const latest = order.latest;
  const badges = [];
  if (order.optedOut) badges.push(h('span', { class: 'pill warn' }, 'Opted out'));
  if (latest) {
    if (latest.finalChannel) badges.push(h('span', { class: 'pill plain mono-tag', title: 'Channel the latest update used', text: latest.finalChannel }));
    if (latest.rerouted) badges.push(h('span', { class: 'pill info' }, 'Rerouted'));
    if (ATTENTION_STATUSES.has(latest.status)) badges.push(h('span', { class: 'pill bad' }, `Update ${messageStatusLabel(latest.status).toLowerCase()}`));
  }
  return badges;
}

/**
 * @param {Order} order
 * @param {Context} context
 * @param {number} index
 * @param {boolean} animate
 */
function renderRow(order, context, index, animate) {
  const next = NEXT_STATUS[order.status];
  const busy = context.pending.has(order.id);
  const tone = order.status === 'delivered' ? 'good' : '';
  return h(
    'li',
    { class: `row ${animate ? 'appear' : ''} ${needsAttention(order) ? 'attention' : ''}`.trim(), '--n': index },
    avatar(order.customerName),
    h(
      'div',
      { class: 'who' },
      h('div', {}, h('strong', { text: order.customerName }), h('span', { class: 'order-no', text: order.number })),
      h('span', { text: order.summary }),
      h(
        'div',
        { class: 'meta' },
        h('span', { class: `pill ${tone}`.trim(), text: context.labels.get(order.status) ?? order.status }),
        renderRoute(order),
        h('span', { class: 'phone-no mono', text: formatPhone(order.phone) }),
        h('span', { text: order.trackingNumber ? `${order.carrier} ` : order.carrier }, order.trackingNumber ? h('span', { class: 'mono', text: order.trackingNumber }) : null),
      ),
    ),
    h(
      'div',
      { class: 'actions' },
      next ? rollButton(next.label, { class: 'btn-primary btn-sm', disabled: busy, onclick: () => context.onAdvance(order, next.status) }) : null,
      h('button', { type: 'button', class: 'btn btn-ghost btn-sm', 'aria-label': `Details for order ${order.number}`, onclick: () => context.onDetails(order) }, 'Details'),
    ),
  );
}

/**
 * @param {HTMLElement} container
 * @param {Order[]} orders
 * @param {string} tab
 * @param {Context} context
 * @param {boolean} animate
 */
export function renderOrders(container, orders, tab, context, animate) {
  const active = TABS.find((entry) => entry.id === tab) ?? TABS[0];
  const shown = orders.filter(active.match);
  if (shown.length === 0) {
    const [title, text] = EMPTY[/** @type {keyof typeof EMPTY} */ (active.id)];
    replace(container, h('div', { class: 'empty' }, h('strong', { text: title }), h('p', { text })));
    return;
  }
  replace(container, h('ul', { class: 'list' }, shown.map((order, index) => renderRow(order, context, index, animate))));
}

/**
 * @param {Order[]} orders
 */
export function countOrders(orders) {
  return {
    open: orders.filter(TABS[1].match).length,
    transit: orders.filter(TABS[2].match).length,
    delivered: orders.filter(TABS[3].match).length,
    attention: orders.filter(needsAttention).length,
  };
}
