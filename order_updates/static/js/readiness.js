import { h, replace } from './dom.js';
import { channelName } from './format.js';

/**
 * @typedef {{ name: string, status: 'ready' | 'missing', detail: string }} ChannelState
 * @typedef {{ onboarded: boolean | null, channels: ChannelState[], fallbackReady: boolean, usSending: 'ready' | 'needs_registration' | 'unknown', hints: string[] }} Readiness
 */

const US_SENDING = {
  ready: 'US sending is ready.',
  needs_registration: 'US sending needs registration before texts can reach US carriers.',
  unknown: 'The US sending state could not be confirmed.',
};

/**
 * @param {Readiness} data
 * @returns {string[]}
 */
function sentences(data) {
  const lines = [];
  if (data.fallbackReady) {
    lines.push('Channel fallback is possible. If one channel fails, Sent can reroute the text to another.');
  } else {
    const whatsappMissing = data.channels.some((channel) => channel.name === 'whatsapp' && channel.status === 'missing');
    const lead = whatsappMissing ? 'WhatsApp is not set up on this account, so texts cannot fall back from WhatsApp to SMS. ' : 'Channel fallback is not possible yet. ';
    lines.push(`${lead}Fallback needs WhatsApp or RCS plus SMS.`);
  }
  lines.push(US_SENDING[data.usSending]);
  return lines;
}

/**
 * @param {HTMLElement} container
 * @param {Readiness | null} data
 */
export function renderReadiness(container, data) {
  if (!data) {
    replace(container, h('p', { class: 'muted', text: 'Readiness could not be loaded. Reload the page to try again.' }));
    return;
  }
  replace(
    container,
    h(
      'ul',
      { class: 'chan-list', 'aria-label': 'Channels' },
      data.channels.map((channel) =>
        h('li', {}, h('span', { class: `pill ${channel.status === 'ready' ? 'good' : 'warn'}`, title: channel.detail }, `${channelName(channel.name)} ${channel.status === 'ready' ? 'ready' : 'missing'}`)),
      ),
    ),
    h(
      'div',
      { class: 'ready-copy' },
      sentences(data).map((line) => h('p', { text: line })),
      data.hints.length ? h('ul', { class: 'hints' }, data.hints.map((hint) => h('li', { text: hint }))) : null,
    ),
  );
}
