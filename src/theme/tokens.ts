/**
 * Semantic tokens from SOCCER_DESIGN_SYSTEM.md.
 * Screens must import these — never scatter hex, spacing, or type sizes.
 */

/** Dark gradient direction: deep teal fading to near-black, mint accent, glass cards. */
export const colorNight = {
  bg: {
    canvas: '#050B0C',
    surface: '#0E1D1E',
    elevated: '#142A2B',
    hover: '#1B3637',
  },
  border: {
    subtle: '#1F3A3B',
    control: '#6E9291',
  },
  text: {
    primary: '#F1FAF8',
    secondary: '#B7CFCB',
    muted: '#8DABA6',
  },
  accent: {
    primary: '#3FD3C0',
    onPrimary: '#04201D',
    subtle: '#0F3A37',
  },
  status: {
    info: '#7CC4FF',
    warning: '#F4C46A',
    warningSubtle: '#3A2C12',
    danger: '#FF9A9A',
  },
  chart: {
    home: '#7CC4FF',
    draw: '#B6A5F5',
    away: '#F4C46A',
  },
} as const;

/** Page background and glass surfaces for the dark gradient direction. */
export const gradient = {
  screen: 'linear-gradient(180deg, #0B4F4B 0%, #0A3433 30%, #061314 62%, #050B0C 100%)',
  hero: 'linear-gradient(135deg, #12756B 0%, #0B4A47 55%, #082B2B 100%)',
} as const;

export const glass = {
  fill: 'rgba(255,255,255,0.06)',
  fillStrong: 'rgba(255,255,255,0.10)',
  border: 'rgba(255,255,255,0.12)',
  scrim: 'rgba(5,11,12,0.92)',
  win: 'rgba(63,211,192,0.16)',
} as const;

/** Light palette is stored so screens never hardcode overrides. Do not apply until requested. */
export const colorLight = {
  bg: {
    canvas: '#FAFBF9',
    surface: '#FFFFFF',
    elevated: '#EAF0F3',
    hover: '#DCE6EB',
  },
  border: {
    subtle: '#D3DEE4',
    control: '#657984',
  },
  text: {
    primary: '#122B24',
    secondary: '#425A68',
    muted: '#526A78',
  },
  accent: {
    primary: '#086044',
    onPrimary: '#FFFFFF',
    subtle: '#E5F3EB',
  },
  status: {
    info: '#175CA4',
    warning: '#805500',
    warningSubtle: '#F6E9C8',
    danger: '#B42332',
  },
  chart: {
    home: '#175CA4',
    draw: '#6941A5',
    away: '#805500',
  },
} as const;

/** Active palette: dark gradient direction (selected after the light editorial theme). */
export const color = colorNight;
export const editorial = {
  headingFamily: 'BarlowCondensed_700Bold',
  headingSize: 38,
  headingLine: 44,
  heroHeight: 164,
  columnMax: 620,
  crestSize: 36,
  navHeight: 64,
  accentPressed: '#064B36',
  teamRed: '#D7192D',
  teamBlue: '#0759CA',
  teamNavy: '#103E83',
  teamSky: '#0079BF',
  onAccentMuted: 'rgba(255,255,255,0.18)',
} as const;

export const space = {
  4: 4,
  8: 8,
  12: 12,
  16: 16,
  20: 20,
  24: 24,
  32: 32,
  40: 40,
  48: 48,
  64: 64,
} as const;

export const radius = {
  input: 8,
  button: 12,
  card: 16,
  pill: 9999,
} as const;

export const type = {
  display: { fontSize: 32, lineHeight: 40, fontWeight: '700' as const },
  h1: { fontSize: 28, lineHeight: 36, fontWeight: '700' as const },
  h2: { fontSize: 22, lineHeight: 30, fontWeight: '600' as const },
  h3: { fontSize: 18, lineHeight: 26, fontWeight: '600' as const },
  body: { fontSize: 16, lineHeight: 24, fontWeight: '400' as const },
  bodySmall: { fontSize: 14, lineHeight: 20, fontWeight: '400' as const },
  label: { fontSize: 14, lineHeight: 20, fontWeight: '600' as const },
  caption: { fontSize: 12, lineHeight: 16, fontWeight: '500' as const },
  score: { fontSize: 32, lineHeight: 40, fontWeight: '700' as const },
} as const;

export type TypeVariant = keyof typeof type;

export const fontFamily = {
  regular: 'Inter_400Regular',
  medium: 'Inter_500Medium',
  semibold: 'Inter_600SemiBold',
  bold: 'Inter_700Bold',
} as const;

export const zIndex = {
  base: 0,
  sticky: 10,
  navigation: 20,
  backdrop: 40,
  dialog: 50,
  toast: 60,
} as const;

export const motion = {
  hover: 120,
  selection: 180,
  sheet: 240,
  // Campaign-day win is a one-shot moment; springs may overshoot past the sheet duration.
  celebrate: 520,
  celebrateHold: 1500,
  stagger: 60,
} as const;

export const layout = {
  gutterMobile: 16,
  gutterTablet: 24,
  gutterDesktop: 32,
  sidebarWidth: 240,
  supportColumn: 320,
  contentMax: 1200,
  breakpointMd: 768,
  breakpointLg: 1200,
  iconControl: 20,
  iconNav: 24,
  crestCard: 32,
  crestHeader: 56,
  touch: 44,
  buttonHeight: 48,
  buttonHeightCompact: 40,
  celebrateMark: 112,
} as const;

export const overlayShadow = {
  shadowColor: '#000000',
  shadowOffset: { width: 0, height: 16 },
  shadowOpacity: 0.28,
  shadowRadius: 48,
  elevation: 16,
} as const;

export function fontFamilyForWeight(weight: string): string {
  if (weight === '700') return fontFamily.bold;
  if (weight === '600' || weight === '650') return fontFamily.semibold;
  if (weight === '500') return fontFamily.medium;
  return fontFamily.regular;
}
