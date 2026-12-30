import { createTheme, darken } from "@mui/material/styles";
import { colors } from "./colors";

export const theme = createTheme({
  cssVariables: true,
  palette: {
    divider: colors.controlBorder,
    background: {
      default: colors.background,
      paper: colors.surface,
    },
    primary: {
      main: colors.primary,
      // This shade also meets AA for normal text on both background colors.
      dark: darken(colors.primary, 0.3),
      contrastText: colors.white,
    },
    secondary: {
      main: colors.accent,
      contrastText: colors.foreground,
    },
    text: {
      primary: colors.foreground,
      secondary: colors.muted,
    },
  },
});
