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

// Backend parity: schemas.py (University MVP contract)
export interface VetResponse {
  id: string;
  full_name: string;
  title?: string | null;
  specialty?: string | null;
  bio?: string | null;
  photo_url?: string | null;
  is_active: boolean;
}

export interface VetListResponse {
  vets: VetResponse[];
}

export interface SlotCreateRequest {
  start_at: string; // ISO 8601 datetime with timezone
  end_at: string; // ISO 8601 datetime with timezone
}

export interface SlotBulkCreateRequest {
  slots: SlotCreateRequest[];
}

export interface SlotResponse {
  id: string;
  vet_id: string;
  start_at: string;
  end_at: string;
  status: string;
}

export interface SlotListResponse {
  slots: SlotResponse[];
}

export interface UniversityBookingRequest {
  vet_id: string;
  slot_id: string;
  pet_name?: string | null;
  pet_species?: string | null;
  service_name?: string | null;
  owner_name: string;
  owner_phone: string;
  owner_email?: string | null;
}

export interface BookingResponse {
  appointment_id: number;
  vet_name: string;
  start_time: string;
  end_time: string;
  status: string;
  google_calendar_link?: string | null;
}

export interface VetCancelRequest {
  reason?: string | null;
}

export interface VetCancelResponse {
  appointment_id: number;
  rebooking_url: string;
  sms_sent: boolean;
}

export interface RebookRequest {
  token: string;
  vet_id: string;
  slot_id: string;
}

export interface RebookResponse {
  new_appointment_id: number;
  vet_name: string;
  start_time: string;
  end_time: string;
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
