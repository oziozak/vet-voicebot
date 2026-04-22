"use client";

import type { TimeSlot } from "@/lib/types";

interface SlotPickerProps {
  slots: TimeSlot[];
  selectedSlotId: string | null;
  onSelectSlot: (slotId: string) => void;
}

function formatSlotDate(value: string): string {
  return new Intl.DateTimeFormat("tr-TR", {
    weekday: "short",
    day: "2-digit",
    month: "2-digit",
  }).format(new Date(value));
}

export function SlotPicker({ slots, selectedSlotId, onSelectSlot }: SlotPickerProps) {
  return (
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 md:grid-cols-4">
      {slots.map((slot) => {
        const isSelected = selectedSlotId === slot.id;
        return (
          <button
            key={slot.id}
            type="button"
            disabled={!slot.isAvailable}
            onClick={() => onSelectSlot(slot.id)}
            className={[
              "rounded-lg border px-3 py-2 text-left text-sm font-medium transition",
              slot.isAvailable
                ? "border-emerald-200 bg-white text-slate-700 hover:border-emerald-500"
                : "cursor-not-allowed border-slate-200 bg-slate-100 text-slate-400",
              isSelected ? "border-emerald-600 bg-emerald-600 text-white" : "",
            ].join(" ")}
          >
            <span className="block text-[11px] font-semibold uppercase tracking-wide opacity-75">
              {formatSlotDate(slot.isoStart)}
            </span>
            <span className="mt-1 block text-sm font-semibold">{slot.start}</span>
          </button>
        );
      })}
    </div>
  );
}
