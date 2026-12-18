import type { RegistrationFormValues } from './registrationSchema'

export type RegistrationRequest = Omit<RegistrationFormValues, 'confirm_password'>

export type RegisteredUser = {
  id: string
  email: string
  role: 'fisher'
}
