/** @typedef {{ code: string, name: string, groups: number[], label?: string }} Country */

/** @type {readonly Country[]} */
const COUNTRIES = [
  { code: '+1', name: 'US / Canada', label: 'United States', groups: [3, 3, 4] },
  { code: '+7', name: 'Russia / Kazakhstan', label: 'Russia', groups: [3, 3, 2, 2] },
  { code: '+20', name: 'Egypt', groups: [2, 4, 4] },
  { code: '+27', name: 'South Africa', groups: [2, 3, 4] },
  { code: '+30', name: 'Greece', groups: [3, 3, 4] },
  { code: '+31', name: 'Netherlands', groups: [1, 4, 4] },
  { code: '+32', name: 'Belgium', groups: [3, 2, 2, 2] },
  { code: '+33', name: 'France', groups: [1, 2, 2, 2, 2] },
  { code: '+34', name: 'Spain', groups: [3, 3, 3] },
  { code: '+36', name: 'Hungary', groups: [2, 3, 4] },
  { code: '+39', name: 'Italy', groups: [3, 3, 4] },
  { code: '+40', name: 'Romania', groups: [3, 3, 3] },
  { code: '+41', name: 'Switzerland', groups: [2, 3, 2, 2] },
  { code: '+43', name: 'Austria', groups: [3, 4, 4] },
  { code: '+44', name: 'United Kingdom', groups: [4, 6] },
  { code: '+45', name: 'Denmark', groups: [2, 2, 2, 2] },
  { code: '+46', name: 'Sweden', groups: [2, 3, 2, 2] },
  { code: '+47', name: 'Norway', groups: [3, 2, 3] },
  { code: '+48', name: 'Poland', groups: [3, 3, 3] },
  { code: '+49', name: 'Germany', groups: [4, 7] },
  { code: '+51', name: 'Peru', groups: [3, 3, 3] },
  { code: '+52', name: 'Mexico', groups: [2, 4, 4] },
  { code: '+54', name: 'Argentina', groups: [2, 4, 4] },
  { code: '+55', name: 'Brazil', groups: [2, 5, 4] },
  { code: '+56', name: 'Chile', groups: [1, 4, 4] },
  { code: '+57', name: 'Colombia', groups: [3, 3, 4] },
  { code: '+60', name: 'Malaysia', groups: [2, 4, 4] },
  { code: '+61', name: 'Australia', groups: [3, 3, 3] },
  { code: '+62', name: 'Indonesia', groups: [3, 4, 4] },
  { code: '+63', name: 'Philippines', groups: [3, 3, 4] },
  { code: '+64', name: 'New Zealand', groups: [2, 3, 4] },
  { code: '+65', name: 'Singapore', groups: [4, 4] },
  { code: '+66', name: 'Thailand', groups: [2, 3, 4] },
  { code: '+81', name: 'Japan', groups: [2, 4, 4] },
  { code: '+82', name: 'South Korea', groups: [2, 4, 4] },
  { code: '+84', name: 'Vietnam', groups: [2, 3, 4] },
  { code: '+86', name: 'China', groups: [3, 4, 4] },
  { code: '+90', name: 'Turkey', groups: [3, 3, 4] },
  { code: '+91', name: 'India', groups: [5, 5] },
  { code: '+92', name: 'Pakistan', groups: [3, 7] },
  { code: '+94', name: 'Sri Lanka', groups: [2, 3, 4] },
  { code: '+234', name: 'Nigeria', groups: [3, 3, 4] },
  { code: '+254', name: 'Kenya', groups: [3, 3, 3] },
  { code: '+351', name: 'Portugal', groups: [3, 3, 3] },
  { code: '+353', name: 'Ireland', groups: [2, 3, 4] },
  { code: '+852', name: 'Hong Kong', groups: [4, 4] },
  { code: '+880', name: 'Bangladesh', groups: [4, 6] },
  { code: '+966', name: 'Saudi Arabia', groups: [2, 3, 4] },
  { code: '+971', name: 'United Arab Emirates', groups: [2, 3, 4] },
  { code: '+977', name: 'Nepal', groups: [3, 3, 4] },
];

const BY_LENGTH = [...COUNTRIES].sort((a, b) => b.code.length - a.code.length);

/** Options for the country select, sorted by the name people look for. */
export const COUNTRY_OPTIONS = COUNTRIES.map((country) => ({
  code: country.code,
  label: `${country.label ?? country.name} (${country.code})`,
})).sort((a, b) => a.label.localeCompare(b.label));

/** @param {string} e164 */
const lookup = (e164) => BY_LENGTH.find((country) => e164.startsWith(country.code));

/**
 * @param {string} digits
 * @param {readonly number[]} sizes
 */
function group(digits, sizes) {
  const parts = [];
  let at = 0;
  for (const size of sizes) {
    if (at >= digits.length) break;
    parts.push(digits.slice(at, at + size));
    at += size;
  }
  if (at < digits.length) parts.push(digits.slice(at));
  return parts;
}

/**
 * Formats +14155550132 as +1 415 555 0132 and +442071234567 as +44 2071 234567.
 * @param {string} e164
 */
export function formatPhone(e164) {
  const country = lookup(e164);
  return country ? `${country.code} ${group(e164.slice(country.code.length), country.groups).join(' ')}` : e164;
}

/** @param {string} e164 */
export function countryName(e164) {
  return lookup(e164)?.name ?? 'International';
}

/**
 * Turns what a person typed into E.164, or returns null when it is not a valid number.
 * A number that starts with + or 00 carries its own country code. Anything else uses the chosen code.
 * @param {string} typed
 * @param {string} code
 */
export function normalizePhone(typed, code) {
  const trimmed = typed.trim();
  const digits = trimmed.replace(/\D/g, '');
  if (!digits) return null;
  let phone;
  if (trimmed.startsWith('+')) phone = `+${digits}`;
  else if (digits.startsWith('00')) phone = `+${digits.slice(2)}`;
  else if (code === '+1') phone = `+1${digits.length === 11 && digits.startsWith('1') ? digits.slice(1) : digits}`;
  else phone = `${code}${digits.replace(/^0+/, '')}`;
  if (!/^\+[1-9]\d{7,14}$/.test(phone)) return null;
  return phone.startsWith('+1') && phone.length !== 12 ? null : phone;
}
