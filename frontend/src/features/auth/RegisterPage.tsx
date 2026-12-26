import { useState, type HTMLInputTypeAttribute } from "react";
import { Controller, useForm } from "react-hook-form";
import { Link } from "react-router-dom";
import {
  Alert,
  Box,
  Button,
  Container,
  Grid,
  MenuItem,
  Paper,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import { SiteFooter, SiteHeader } from "../../shared/layout/SiteChrome";
import { RegistrationError, registerUser } from "./api";
import {
  registrationDefaults,
  registrationResolver,
  type RegistrationFormValues,
} from "./registrationSchema";
import type { RegisteredUser, RegistrationRequest } from "./types";

export function RegisterPage() {
  const [created, setCreated] = useState<RegisteredUser | null>(null);
  const {
    register,
    control,
    handleSubmit,
    reset,
    setError,
    setFocus,
    formState: { errors, isSubmitting },
  } = useForm<RegistrationFormValues>({
    defaultValues: registrationDefaults,
    resolver: registrationResolver,
  });

  async function submit(values: RegistrationFormValues) {
    const payload: RegistrationRequest = {
      first_name: values.first_name,
      last_name: values.last_name,
      email: values.email,
      birth_date: values.birth_date,
      gender: values.gender,
      country: values.country,
      street: values.street,
      street_number: values.street_number,
      password: values.password,
    };
    try {
      const user = await registerUser(payload);
      reset();
      setCreated(user);
    } catch (error) {
      const failure =
        error instanceof RegistrationError
          ? error
          : new RegistrationError("Registracija trenutno nije dostupna.", 0);
      let firstField: keyof RegistrationFormValues | undefined;
      for (const [name, message] of Object.entries(failure.fields)) {
        if (Object.hasOwn(registrationDefaults, name)) {
          const field = name as keyof RegistrationFormValues;
          setError(field, { type: "server", message });
          firstField ??= field;
        }
      }
      if (failure.status === 409) {
        setError("email", { type: "server", message: failure.message });
        firstField = "email";
      }
      setError("root.server", {
        message:
          failure.status === 422 ? "Proverite unete podatke." : failure.message,
      });
      const focusField = firstField;
      if (focusField) window.setTimeout(() => setFocus(focusField), 0);
    }
  }

  function textField(
    name: keyof RegistrationFormValues,
    label: string,
    options: {
      type?: HTMLInputTypeAttribute;
      autoComplete?: string;
      maxLength?: number;
    } = {},
  ) {
    const { ref, ...binding } = register(name);
    return (
      <TextField
        {...binding}
        inputRef={ref}
        id={`register-${name}`}
        fullWidth
        required
        label={label}
        type={options.type ?? "text"}
        autoComplete={options.autoComplete}
        disabled={isSubmitting}
        error={Boolean(errors[name])}
        helperText={errors[name]?.message}
        slotProps={{
          htmlInput: { maxLength: options.maxLength },
          ...(options.type === "date" ? { inputLabel: { shrink: true } } : {}),
        }}
      />
    );
  }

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
        maxWidth="md"
        sx={{ py: { xs: 4, md: 7 } }}
      >
        <Paper
          variant="outlined"
          sx={{
            p: { xs: 2.5, sm: 4, md: 5 },
            borderRadius: 4,
            bgcolor: "background.paper",
          }}
        >
          {created ? (
            <Stack spacing={3} role="status">
              <Typography component="h1" variant="h4">
                Nalog je kreiran
              </Typography>
              <Alert severity="success">
                Uspešno ste kreirali nalog za {created.email}.
              </Alert>
              <Box>
                <Button component={Link} to="/login" variant="contained">
                  Prijavi se
                </Button>
              </Box>
            </Stack>
          ) : (
            <Stack spacing={3}>
              <Box>
                <Typography component="h1" variant="h4" sx={{ mb: 2 }}>
                  Pridruži se zajednici
                </Typography>
                <Typography color="text.secondary">
                  Kreiraj nalog i sačuvaj svoja iskustva kraj vode.
                </Typography>
              </Box>
              <Box
                component="form"
                noValidate
                aria-label="Registracija"
                aria-busy={isSubmitting}
                onSubmit={handleSubmit(submit)}
              >
                <Stack spacing={3}>
                  {errors.root?.server?.message && (
                    <Alert severity="error">{errors.root.server.message}</Alert>
                  )}
                  <Grid container spacing={2.5}>
                    <Grid size={{ xs: 12, sm: 6 }}>
                      {textField("first_name", "Ime", {
                        autoComplete: "given-name",
                        maxLength: 100,
                      })}
                    </Grid>
                    <Grid size={{ xs: 12, sm: 6 }}>
                      {textField("last_name", "Prezime", {
                        autoComplete: "family-name",
                        maxLength: 100,
                      })}
                    </Grid>
                    <Grid size={12}>
                      {textField("email", "Imejl adresa", {
                        type: "email",
                        autoComplete: "email",
                        maxLength: 254,
                      })}
                    </Grid>
                    <Grid size={{ xs: 12, sm: 6 }}>
                      {textField("birth_date", "Datum rođenja", {
                        type: "date",
                        autoComplete: "bday",
                      })}
                    </Grid>
                    <Grid size={{ xs: 12, sm: 6 }}>
                      <Controller
                        name="gender"
                        control={control}
                        render={({ field: { ref, ...field } }) => (
                          <TextField
                            {...field}
                            inputRef={ref}
                            id="register-gender"
                            select
                            fullWidth
                            required
                            label="Pol"
                            disabled={isSubmitting}
                            error={Boolean(errors.gender)}
                            helperText={errors.gender?.message}
                          >
                            <MenuItem value="muski">Muški</MenuItem>
                            <MenuItem value="zenski">Ženski</MenuItem>
                            <MenuItem value="drugo">Drugo</MenuItem>
                            <MenuItem value="unspecified">
                              Ne želim da navedem
                            </MenuItem>
                          </TextField>
                        )}
                      />
                    </Grid>
                    <Grid size={12}>
                      {textField("country", "Država", {
                        autoComplete: "country-name",
                        maxLength: 100,
                      })}
                    </Grid>
                    <Grid size={{ xs: 12, sm: 8 }}>
                      {textField("street", "Ulica", {
                        autoComplete: "address-line1",
                        maxLength: 150,
                      })}
                    </Grid>
                    <Grid size={{ xs: 12, sm: 4 }}>
                      {textField("street_number", "Kućni broj", {
                        autoComplete: "address-line2",
                        maxLength: 20,
                      })}
                    </Grid>
                    <Grid size={{ xs: 12, sm: 6 }}>
                      {textField("password", "Lozinka", {
                        type: "password",
                        autoComplete: "new-password",
                        maxLength: 128,
                      })}
                    </Grid>
                    <Grid size={{ xs: 12, sm: 6 }}>
                      {textField("confirm_password", "Potvrda lozinke", {
                        type: "password",
                        autoComplete: "new-password",
                        maxLength: 128,
                      })}
                    </Grid>
                  </Grid>
                  <Typography variant="body2" color="text.secondary">
                    Lozinka treba da ima od 8 do 128 znakova.
                  </Typography>
                  <Button
                    type="submit"
                    variant="contained"
                    size="large"
                    disabled={isSubmitting}
                    sx={{
                      alignSelf: { xs: "stretch", sm: "flex-start" },
                      px: 4,
                    }}
                  >
                    {isSubmitting ? "Kreiranje naloga…" : "Kreiraj nalog"}
                  </Button>
                </Stack>
              </Box>
            </Stack>
          )}
        </Paper>
      </Container>
      <SiteFooter />
    </div>
  );
}
