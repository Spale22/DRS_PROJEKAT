import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import {
  Alert,
  Box,
  Button,
  Container,
  Paper,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import { SiteFooter, SiteHeader } from "../../shared/layout/SiteChrome";
import { ApiError } from "../../shared/api/client";
import { useAuth } from "./authContext";
import {
  loginDestination,
  loginResolver,
  type LoginValues,
} from "./loginSchema";

export function LoginPage() {
  const auth = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const destination = loginDestination(location.state);
  const [blockedUntil, setBlockedUntil] = useState(0);
  const [now, setNow] = useState(() => Date.now());
  const remaining = Math.max(0, Math.ceil((blockedUntil - now) / 1000));
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<LoginValues>({
    defaultValues: { email: "", password: "" },
    resolver: loginResolver,
  });
  useEffect(() => {
    if (!blockedUntil) return;
    const interval = window.setInterval(() => {
      const time = Date.now();
      setNow(time);
      if (time >= blockedUntil) window.clearInterval(interval);
    }, 1000);
    return () => window.clearInterval(interval);
  }, [blockedUntil]);

  async function submit(values: LoginValues) {
    try {
      await auth.login(values.email, values.password);
      navigate(destination, { replace: true });
    } catch (error) {
      const failure =
        error instanceof ApiError
          ? error
          : new ApiError("Prijava trenutno nije dostupna.");
      for (const name of ["email", "password"] as const) {
        if (failure.fields[name])
          setError(name, { type: "server", message: failure.fields[name] });
      }
      if (failure.status === 429 && failure.retryAfterSeconds > 0) {
        const time = Date.now();
        setNow(time);
        setBlockedUntil(time + failure.retryAfterSeconds * 1000);
      }
      setError("root.server", { message: failure.message });
    }
  }

  // Keep the submitted form mounted while login is pending so errors remain visible.
  if (auth.status === "authenticated" && !isSubmitting)
    return <Navigate replace to={destination} />;

  return (
    <div className="angler-page">
      <SiteHeader
        action={
          <Link className="join-button" to="/">
            Nazad na početnu
          </Link>
        }
      />
      <Container
        component="main"
        id="main"
        maxWidth="sm"
        sx={{ py: { xs: 4, md: 7 } }}
      >
        <Paper variant="outlined" sx={{ p: { xs: 3, sm: 5 }, borderRadius: 4 }}>
          <Stack spacing={3}>
            {auth.passwordChanged && (
              <Alert severity="success">
                Lozinka je promenjena. Prijavite se ponovo novom lozinkom.
              </Alert>
            )}
            <Box>
              <Typography component="h1" variant="h4">
                Dobro došli nazad
              </Typography>
              <Typography color="text.secondary" sx={{ mt: 2 }}>
                Prijavite se svojim imejlom i lozinkom.
              </Typography>
            </Box>
            {auth.status === "unavailable" && (
              <Alert
                severity="warning"
                action={
                  <Button onClick={() => void auth.reload()}>
                    Pokušaj ponovo
                  </Button>
                }
              >
                Postojeća sesija trenutno ne može da se proveri.
              </Alert>
            )}
            <Box
              component="form"
              aria-label="Prijava"
              noValidate
              aria-busy={isSubmitting}
              onSubmit={(event) => {
                void handleSubmit(submit)(event);
              }}
            >
              <Stack spacing={3}>
                {errors.root?.server?.message && (
                  <Alert severity="error">{errors.root.server.message}</Alert>
                )}
                {remaining > 0 && (
                  <Alert severity="warning" role="status">
                    Pokušajte ponovo za {remaining} s.
                  </Alert>
                )}
                {(["email", "password"] as const).map((name) => {
                  const { ref, ...binding } = register(name);
                  return (
                    <TextField
                      key={name}
                      {...binding}
                      inputRef={ref}
                      fullWidth
                      required
                      id={`login-${name}`}
                      label={name === "email" ? "Imejl adresa" : "Lozinka"}
                      type={name === "email" ? "email" : "password"}
                      autoComplete={
                        name === "email" ? "username" : "current-password"
                      }
                      disabled={isSubmitting || auth.busy}
                      error={Boolean(errors[name])}
                      helperText={errors[name]?.message}
                      slotProps={{
                        htmlInput: { maxLength: name === "email" ? 254 : 128 },
                      }}
                    />
                  );
                })}
                <Button
                  type="submit"
                  variant="contained"
                  size="large"
                  disabled={
                    isSubmitting ||
                    auth.busy ||
                    auth.status === "checking" ||
                    remaining > 0
                  }
                >
                  {isSubmitting ? "Prijavljivanje…" : "Prijavi se"}
                </Button>
                <Typography variant="body2">
                  Nemate nalog? <Link className="inline-account-link" to="/register">Kreirajte nalog</Link>.
                </Typography>
              </Stack>
            </Box>
          </Stack>
        </Paper>
      </Container>
      <SiteFooter />
    </div>
  );
}
