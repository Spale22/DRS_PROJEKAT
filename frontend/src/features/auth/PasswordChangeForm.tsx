import { useForm } from "react-hook-form";
import {
  Alert,
  Box,
  Button,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import { ApiError } from "../../shared/api/client";
import { useAuth } from "./authContext";
import {
  passwordDefaults,
  passwordResolver,
  type PasswordValues,
} from "./passwordSchema";

const labels = {
  current_password: "Trenutna lozinka",
  new_password: "Nova lozinka",
  confirm_password: "Potvrda nove lozinke",
};

export function PasswordChangeForm() {
  const auth = useAuth();
  const {
    register,
    handleSubmit,
    reset,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<PasswordValues>({
    defaultValues: passwordDefaults,
    resolver: passwordResolver,
  });
  async function submit(values: PasswordValues) {
    try {
      await auth.changePassword(values.current_password, values.new_password);
      reset(passwordDefaults);
    } catch (error) {
      const failure =
        error instanceof ApiError
          ? error
          : new ApiError(
              "Promena lozinke nije potvrđena. Proverite prijavu pre ponovnog pokušaja.",
            );
      reset(passwordDefaults);
      for (const [name, message] of Object.entries(failure.fields)) {
        if (Object.hasOwn(labels, name))
          setError(name as keyof PasswordValues, { message });
      }
      const uncertain =
        [0, 502, 503].includes(failure.status) &&
        failure.code !== "session_changed";
      setError("root.server", {
        message: uncertain
          ? "Promena lozinke nije potvrđena. Proverite prijavu novom lozinkom pre ponovnog pokušaja."
          : failure.message,
      });
    }
  }
  return (
    <Box
      component="form"
      noValidate
      aria-label="Promena lozinke"
      aria-busy={isSubmitting}
      onSubmit={handleSubmit(submit)}
    >
      <Stack spacing={3}>
        <Typography component="h2" variant="h5">
          Promena lozinke
        </Typography>
        <Typography color="text.secondary">
          Posle promene sve postojeće sesije prestaju da važe. Potrebna je nova
          prijava.
        </Typography>
        {errors.root?.server?.message && (
          <Alert severity="error">{errors.root.server.message}</Alert>
        )}
        {(Object.keys(labels) as (keyof PasswordValues)[]).map((name) => {
          const { ref, ...binding } = register(name);
          return (
            <TextField
              key={name}
              {...binding}
              inputRef={ref}
              id={`password-${name}`}
              label={labels[name]}
              fullWidth
              required
              type="password"
              autoComplete={
                name === "current_password"
                  ? "current-password"
                  : "new-password"
              }
              disabled={isSubmitting || auth.busy}
              error={Boolean(errors[name])}
              helperText={errors[name]?.message}
              slotProps={{ htmlInput: { maxLength: 128 } }}
            />
          );
        })}
        <Button
          type="submit"
          variant="contained"
          disabled={isSubmitting || auth.busy}
        >
          {isSubmitting ? "Promena…" : "Promeni lozinku"}
        </Button>
      </Stack>
    </Box>
  );
}
