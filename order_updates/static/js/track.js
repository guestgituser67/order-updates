import { api, ApiError, errorMessage } from './api.js';
import { $, h, replace } from './dom.js';
import { formatDateTime, formatDay } from './format.js';

const main = $('#main');

const CHECK = () => {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  for (const [key, value] of Object.entries({ viewBox: '0 0 24 24', width: '12', height: '12', fill: 'none', stroke: 'currentColor', 'stroke-width': '4', 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true' })) {
    svg.setAttribute(key, value);
  }
  const path = document.createElementNS(ns, 'path');
  path.setAttribute('d', 'M5 12l5 5 9-10');
  svg.append(path);
  return svg;
};

/**
 * @typedef {{ kind: string, label: string, done: boolean, at: string | null }} Step
 * @typedef {{ businessName: string, orderNumber: string, firstName: string, status: string, summary: string, carrier: string, trackingNumber: string | null, deliveryDate: string | null, steps: Step[] }} Tracking
 */

/**
 * @param {Step[]} steps
 */
function renderSteps(steps) {
  const lastDone = steps.map((step) => step.done).lastIndexOf(true);
  return h(
    'ol',
    { class: 'track-steps', 'aria-label': 'Order progress' },
    steps.map((step, index) =>
      h(
        'li',
        { class: `${step.done ? 'done' : ''} ${index === lastDone ? 'current' : ''}`.trim(), 'aria-current': index === lastDone ? 'step' : null },
        h('span', { class: 'dot' }, step.done ? CHECK() : null),
        h('div', {}, h('strong', { text: step.label }), h('small', { text: step.at ? formatDateTime(step.at) : step.done ? 'Done' : 'Not yet' })),
      ),
    ),
  );
}

/**
 * @param {string} label
 * @param {string} value
 * @param {string} [className]
 */
const fact = (label, value, className) => h('div', {}, h('dt', { text: label }), h('dd', { text: value, class: className }));

/** @param {Tracking} order */
function render(order) {
  $('#business').textContent = order.businessName;
  document.title = `Order ${order.orderNumber} from ${order.businessName}`;
  const done = order.steps.filter((step) => step.done);
  const current = done.length ? done[done.length - 1].label : 'Received';

  replace(
    main,
    h(
      'section',
      { class: 'band pad rise' },
      h('div', { class: 'track-head' }, h('p', { class: 'eyebrow', text: 'Order status' }), h('h1', { text: `Order ${order.orderNumber}` }), h('p', { class: 'lede', text: `Hi ${order.firstName}, here is where your order stands. The latest update is ${current.toLowerCase()}.` })),
    ),
    h('section', { class: 'band pad rise', style: '--d: 1', 'aria-label': 'Progress' }, renderSteps(order.steps)),
    h(
      'section',
      { class: 'band pad rise', style: '--d: 2', 'aria-label': 'Order details' },
      h(
        'dl',
        { class: 'details', style: 'margin: 0' },
        fact('Items', order.summary),
        fact('Carrier', order.carrier),
        fact('Tracking number', order.trackingNumber ?? 'Not assigned yet', order.trackingNumber ? 'mono' : undefined),
        fact('Expected delivery', order.deliveryDate ? formatDay(order.deliveryDate) : 'Not set yet'),
      ),
    ),
  );
}

/**
 * @param {string} title
 * @param {string} text
 */
function renderMessage(title, text) {
  replace(main, h('section', { class: 'band pad' }, h('div', { class: 'notfound' }, h('p', { class: 'eyebrow', text: 'Tracking' }), h('h1', { text: title }), h('p', { class: 'lede', text }))));
}

async function start() {
  const token = window.location.pathname.split('/').filter(Boolean).pop() ?? '';
  try {
    render(await api(`/api/track/${encodeURIComponent(token)}`));
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) {
      renderMessage('We could not find that order.', 'Check that you opened the full link from your text message. If it still does not work, contact the shop that sent it.');
    } else {
      renderMessage('We could not load your order.', errorMessage(error));
    }
  }
}

start();
