import type { SlotResponse, TimeSlot } from "./types";

export function formatDateTime(value: string): string {
  return new Intl.DateTimeFormat("tr-TR", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value));
}

export function formatTime(value: string): string {
  return new Intl.DateTimeFormat("tr-TR", {
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}

export function todayIsoDate(): string {
  return new Date().toISOString().slice(0, 10);
}

export function addDaysIsoDate(days: number): string {
  const next = new Date();
  next.setDate(next.getDate() + days);
  return next.toISOString().slice(0, 10);
}

export function toTimeSlot(slot: SlotResponse): TimeSlot {
  return {
    id: slot.id,
    start: formatTime(slot.start_at),
    end: formatTime(slot.end_at),
    isAvailable: slot.status === "available",
    isoStart: slot.start_at,
    isoEnd: slot.end_at,
  };
}
