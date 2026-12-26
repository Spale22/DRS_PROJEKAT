import CssBaseline from "@mui/material/CssBaseline";
import GlobalStyles from "@mui/material/GlobalStyles";
import { ThemeProvider } from "@mui/material/styles";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App.tsx";
import { theme } from "./shared/theme/theme";
import { colors } from "./shared/theme/colors";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ThemeProvider theme={theme}>
      <CssBaseline />
      <GlobalStyles
        styles={{
          ":root": Object.fromEntries(
            Object.entries(colors).map(([name, value]) => [
              `--app-${name}`,
              value,
            ]),
          ),
        }}
      />
      <App />
    </ThemeProvider>
  </StrictMode>,
);
