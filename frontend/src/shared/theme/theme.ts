import { common } from '@mui/material/colors'
import { createTheme, darken } from '@mui/material/styles'
import { colors } from './colors'

export const theme = createTheme({
  cssVariables: true,
  palette: {
    background: {
      default: colors.background,
      paper: colors.surface,
    },
    primary: {
      main: colors.primary,
      // This shade also meets AA for normal text on both background colors.
      dark: darken(colors.primary, 0.3),
      contrastText: common.white,
    },
    secondary: {
      main: colors.accent,
      contrastText: colors.foreground,
    },
    text: {
      primary: colors.foreground,
    },
  },
})
