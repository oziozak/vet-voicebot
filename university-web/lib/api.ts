import { getToken } from "./auth";
import type {
  AppointmentMeItem,
  AppointmentMeListResponse,
  BookingRequest,
  BookingResponse,
  CancelByPatientRequest,
  RebookRequest,
  RebookResponse,
  RebookValidateResponse,
  SlotCreateRequest,
  SlotDeleteResponse,
  SlotListResponse,
  SlotResponse,
  UserRead,
  VetCancelRequest,
  VetCancelResponse,
  VetDetailResponse,
  VetListResponse,
  VetResponse,
  VetSelfUpdateRequest,
} from "./types";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
const CLINIC_SLUG = process.env.NEXT_PUBLIC_CLINIC_SLUG ?? "default";

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

function buildPath(path: string): string {
  return `${API_BASE_URL}${path}`;
}

async function parseError(response: Response): Promise<never> {
  const contentType = response.headers.get("content-type") ?? "";
  let message = `API hatasi: ${response.status}`;

  if (contentType.includes("application/json")) {
    const payload = (await response.json()) as {
      detail?:
        | string
        | { msg?: string }[]
        | {
            code?: string;
            reason?: string;
            message?: string;
          };
      message?:
        | string
        | {
            code?: string;
            reason?: string;
            message?: string;
          };
      error?: string;
    };
    if (typeof payload.detail === "string") {
      message = payload.detail;
    } else if (Array.isArray(payload.detail) && payload.detail[0]?.msg) {
      message = payload.detail[0].msg;
    } else if (
      payload.detail &&
      typeof payload.detail === "object" &&
      !Array.isArray(payload.detail)
    ) {
      message = payload.detail.reason || payload.detail.message || message;
    } else if (payload.message) {
      if (typeof payload.message === "string") {
        message = payload.message;
      } else {
        message = payload.message.reason || payload.message.message || message;
      }
    } else if (payload.error) {
      message = payload.error;
    }
  } else {
    const text = await response.text();
    if (text) {
      message = text;
    }
  }

  throw new ApiError(message, response.status);
}

export async function apiFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getToken();
  const headers = new Headers(options.headers);

  if (!headers.has("Content-Type") && options.body && !(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }

  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const response = await fetch(buildPath(path), {
    ...options,
    headers,
  });

  if (!response.ok) {
    return parseError(response);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  const contentType = response.headers.get("content-type") ?? "";
  if (!contentType.includes("application/json")) {
    return undefined as T;
  }

  return (await response.json()) as T;
}

function universityPath(clinicSlug: string, suffix: string): string {
  return `/api/v1/${clinicSlug}/university${suffix}`;
}

export function getClinicSlug(): string {
  return CLINIC_SLUG;
}

export const getCurrentUser = () => apiFetch<UserRead>("/users/me");

export const getVets = (clinicSlug: string) =>
  apiFetch<VetListResponse>(universityPath(clinicSlug, "/vets"));

export const getVetDetail = (clinicSlug: string, vetId: string) =>
  apiFetch<VetDetailResponse>(universityPath(clinicSlug, `/vets/${vetId}`));

export const getAvailableSlots = (clinicSlug: string, vetId: string, dateFrom: string, dateTo: string) =>
  apiFetch<SlotListResponse>(
    universityPath(
      clinicSlug,
      `/vets/${vetId}/slots?date_from=${encodeURIComponent(dateFrom)}&date_to=${encodeURIComponent(dateTo)}`,
    ),
  );

export const createAppointment = (clinicSlug: string, data: BookingRequest) =>
  apiFetch<BookingResponse>(universityPath(clinicSlug, "/appointments"), {
    method: "POST",
    body: JSON.stringify(data),
  });

export const getMyAppointments = async (clinicSlug: string): Promise<AppointmentMeItem[]> => {
  const response = await apiFetch<AppointmentMeListResponse>(universityPath(clinicSlug, "/appointments/me"));
  return response.appointments;
};

export const cancelAppointment = (clinicSlug: string, appointmentId: number, data: CancelByPatientRequest = {}) =>
  apiFetch<void>(universityPath(clinicSlug, `/appointments/${appointmentId}/cancel-by-patient`), {
    method: "POST",
    body: JSON.stringify(data),
  });

export const validateRebookToken = (clinicSlug: string, token: string) =>
  apiFetch<RebookValidateResponse>(
    universityPath(clinicSlug, `/appointments/rebook/validate?token=${encodeURIComponent(token)}`),
  );

export const rebook = (clinicSlug: string, data: RebookRequest) =>
  apiFetch<RebookResponse>(universityPath(clinicSlug, "/appointments/rebook"), {
    method: "POST",
    body: JSON.stringify(data),
  });

export const getMyVetProfile = (clinicSlug: string) =>
  apiFetch<VetDetailResponse>(universityPath(clinicSlug, "/vets/me"));

export const updateMyVetProfile = (clinicSlug: string, data: VetSelfUpdateRequest) =>
  apiFetch<VetDetailResponse>(universityPath(clinicSlug, "/vets/me"), {
    method: "PATCH",
    body: JSON.stringify(data),
  });

export const getMyVetSlots = (clinicSlug: string, dateFrom: string, dateTo: string) =>
  apiFetch<SlotListResponse>(
    universityPath(
      clinicSlug,
      `/vets/me/slots?date_from=${encodeURIComponent(dateFrom)}&date_to=${encodeURIComponent(dateTo)}`,
    ),
  );

export const createMyVetSlot = (clinicSlug: string, data: SlotCreateRequest) =>
  apiFetch<SlotResponse>(universityPath(clinicSlug, "/vets/me/slots"), {
    method: "POST",
    body: JSON.stringify(data),
  });

export const deleteMyVetSlot = (clinicSlug: string, slotId: string) =>
  apiFetch<SlotDeleteResponse>(universityPath(clinicSlug, `/vets/me/slots/${slotId}`), {
    method: "DELETE",
  });

export const getMyVetAppointments = async (clinicSlug: string): Promise<AppointmentMeItem[]> => {
  const response = await apiFetch<AppointmentMeListResponse>(universityPath(clinicSlug, "/appointments/vets/me"));
  return response.appointments;
};

export const cancelVetAppointment = (clinicSlug: string, appointmentId: number, data: VetCancelRequest = {}) =>
  apiFetch<VetCancelResponse>(universityPath(clinicSlug, `/appointments/${appointmentId}/cancel-by-vet`), {
    method: "POST",
    body: JSON.stringify(data),
  });

export const getClinicVetsForDashboard = async (clinicSlug: string): Promise<VetResponse[]> => {
  const response = await getVets(clinicSlug);
  return response.vets;
};
