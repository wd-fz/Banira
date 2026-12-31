import {
  Hct, argbFromHex, hexFromArgb, SchemeContent, SchemeExpressive, SchemeFidelity, SchemeFruitSalad,
  SchemeMonochrome, SchemeNeutral, SchemeRainbow, SchemeTonalSpot, SchemeVibrant,
} from '@material/material-color-utilities'
import type { Accent, Appearance, ColorStyle } from '../app/models'

const originalSeeds = { violet: '#7256b2', teal: '#277a66', blue: '#3e6faf' } as const

export function seedHex(accent: Accent) {
  return accent === 'violet' || accent === 'teal' || accent === 'blue' ? originalSeeds[accent] : accent
}

const schemes = {
  tonalSpot: SchemeTonalSpot,
  neutral: SchemeNeutral,
  vibrant: SchemeVibrant,
  expressive: SchemeExpressive,
  rainbow: SchemeRainbow,
  fruitSalad: SchemeFruitSalad,
  monochrome: SchemeMonochrome,
  fidelity: SchemeFidelity,
  content: SchemeContent,
} satisfies Record<ColorStyle, typeof SchemeTonalSpot>

type Palette = Pick<Appearance, 'accent' | 'colorStyle' | 'colorSpec' | 'contrast'>

export function colorScheme(settings: Palette, dark: boolean, style = settings.colorStyle) {
  const source = Hct.fromInt(argbFromHex(seedHex(settings.accent)))
  // DynamicScheme resolves older styles to the 2021 spec without changing the user's preference.
  return new schemes[style](source, dark, settings.contrast / 100, settings.colorSpec)
}

export function themeTokens(appearance: Appearance, dark: boolean, engine = appearance.uiEngine) {
  const black = dark && appearance.pureBlack
  if (engine === 'miuix' && !appearance.miuixMonet) return black ? { '--app-surface': '#000000' } : {}

  const s = colorScheme(appearance, dark)
  return {
    '--app-primary': hexFromArgb(s.primary),
    '--app-on-primary': hexFromArgb(s.onPrimary),
    '--app-primary-container': hexFromArgb(s.primaryContainer),
    '--app-on-primary-container': hexFromArgb(s.onPrimaryContainer),
    '--app-on-secondary': hexFromArgb(s.onSecondary),
    '--app-on-tertiary': hexFromArgb(s.onTertiary),
    '--app-secondary': hexFromArgb(s.secondary),
    '--app-secondary-container': hexFromArgb(s.secondaryContainer),
    '--app-on-secondary-container': hexFromArgb(s.onSecondaryContainer),
    '--app-tertiary': hexFromArgb(s.tertiary),
    '--app-tertiary-container': hexFromArgb(s.tertiaryContainer),
    '--app-on-tertiary-container': hexFromArgb(s.onTertiaryContainer),
    '--app-surface': black ? '#000000' : hexFromArgb(s.surface),
    '--app-paper': hexFromArgb(dark ? s.surfaceContainerLow : s.surfaceContainerLowest),
    '--app-surface-low': hexFromArgb(dark ? s.surfaceContainer : s.surfaceContainerLow),
    '--app-surface-container': hexFromArgb(dark ? s.surfaceContainerHigh : s.surfaceContainer),
    '--app-surface-high': hexFromArgb(s.surfaceContainerHighest),
    '--app-on-surface': hexFromArgb(s.onSurface),
    '--app-muted': hexFromArgb(s.onSurfaceVariant),
    '--app-outline': hexFromArgb(s.outline),
    '--app-border': hexFromArgb(s.outlineVariant),
    '--app-error': hexFromArgb(s.error),
    '--app-on-error': hexFromArgb(s.onError),
    '--app-error-container': hexFromArgb(s.errorContainer),
    '--app-on-error-container': hexFromArgb(s.onErrorContainer),
  }
}
