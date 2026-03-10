export type UserRole = "personel" | "admin" | "superadmin" | "customer" | "vet";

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

export interface JwtLoginResponse {
  access_token: string;
  token_type: "bearer" | string;
}

export interface VetResponse {
  id: string;
  full_name: string;
  title?: string | null;
  specialty?: string | null;
  bio?: string | null;
  photo_url?: string | null;
  is_active: boolean;
}

export interface VetDetailResponse extends VetResponse {
  phone?: string | null;
  email?: string | null;
}

export interface VetListResponse {
  vets: VetResponse[];
}

export interface SlotCreateRequest {
  start_at: string;
  end_at: string;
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

export interface SlotDeleteResponse {
  deleted: boolean;
  slot_id: string;
}

export interface BookingRequest {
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

export interface AppointmentMeItem {
  appointment_id: number;
  vet_id?: string | null;
  vet_name?: string | null;
  start_time: string;
  end_time: string;
  status?: string | null;
  service_name?: string | null;
}

export interface AppointmentMeListResponse {
  appointments: AppointmentMeItem[];
}

export interface CancelByPatientRequest {
  reason?: string | null;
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

export interface RebookValidateResponse {
  valid: boolean;
  clinic_id: number;
  appointment_id: number;
  patient_user_id: string;
  preferred_vet_id?: string | null;
  preferred_vet_name?: string | null;
  original_start_time?: string | null;
  original_end_time?: string | null;
  original_service_name?: string | null;
}

export interface VetCancelRequest {
  reason?: string | null;
}

export interface VetCancelResponse {
  appointment_id: number;
  rebooking_url: string;
  sms_sent: boolean;
}

export interface VetSelfUpdateRequest {
  full_name?: string | null;
  title?: string | null;
  specialty?: string | null;
  bio?: string | null;
  phone?: string | null;
  email?: string | null;
  photo_path?: string | null;
}

export interface TimeSlot {
  id: string;
  start: string;
  end: string;
  isAvailable: boolean;
  isoStart?: string;
  isoEnd?: string;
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

export interface AppointmentSummary {
  id: string;
  vetId: string;
  vetName: string;
  service: string;
  date: string;
  time: string;
  status: string;
  clinic: string;
}
