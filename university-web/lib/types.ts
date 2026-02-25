export type UserRole = "personel" | "admin" | "superadmin" | "customer";

export interface UserRead {
  id: string;
  email: string;
  is_active: boolean;
  is_superuser: boolean;
  is_verified: boolean;
  full_name?: string | null;
  phone_number?: string | null;
  role: UserRole | string;
  clinic_id?: number | null;
}

export interface UserCreate {
  email: string;
  password: string;
  full_name?: string | null;
  phone_number?: string | null;
  role?: UserRole | string;
}

export interface UserUpdate {
  full_name?: string | null;
  phone_number?: string | null;
  role?: UserRole | string;
}

export interface ClinicCtx {
  id: string;
  name: string;
  calendar_id?: string | null;
  timezone: string;
  working_hours_start: number;
  working_hours_end: number;
  appointment_duration_minutes: number;
  slug: string;
  slot_minutes: number;
  phone_number?: string | null;
  email?: string | null;
  business_type: "vet" | "beauty" | string;
}

export interface AppointmentCreateInput {
  appointment_date: string;
  appointment_time: string;
  pet_name?: string | null;
  service: string;
  owner_name?: string | null;
  owner_email?: string | null;
  owner_phone?: string | null;
}

export interface ModifyAppointmentInput {
  owner_phone?: string | null;
  current_date?: string | null;
  current_time?: string | null;
  new_date?: string | null;
  new_time?: string | null;
  specific_event_id?: string | null;
}

export interface FindCancellationInput {
  owner_phone: string;
  appointment_date?: string | null;
  appointment_time?: string | null;
}

export interface CancellationInput {
  owner_phone: string;
  reason: string;
  appointment_date?: string | null;
  appointment_time?: string | null;
  event_id?: string | null;
}

export interface ListAppointmentsInput {
  owner_phone?: string | null;
}

export interface PricingQueryInput {
  user_query: string;
}

export interface JwtLoginResponse {
  access_token: string;
  token_type: "bearer" | string;
}

export interface VetProfile {
  id: string;
  name: string;
  title: string;
  specialties: string[];
  hospital: string;
  city: string;
  district: string;
  rating: number;
  reviewCount: number;
  bio: string;
  image: string;
  nextAvailable: string;
}

export interface TimeSlot {
  id: string;
  start: string;
  end: string;
  isAvailable: boolean;
}

export interface AppointmentSummary {
  id: string;
  vetId: string;
  vetName: string;
  service: string;
  date: string;
  time: string;
  status: "onaylandi" | "beklemede" | "tamamlandi" | "iptal";
  clinic: string;
}
