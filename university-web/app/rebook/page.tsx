"use client";

import { Suspense, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Navbar } from "@/components/Navbar";
import { SlotPicker } from "@/components/SlotPicker";
import { getAvailableSlots, getClinicSlug, getVetDetail, rebook, validateRebookToken } from "@/lib/api";
import { addDaysIsoDate, formatDateTime, toTimeSlot } from "@/lib/format";
import type { RebookValidateResponse, SlotResponse, VetDetailResponse } from "@/lib/types";

export default function RebookPage() {
  return (
    <>
      <Navbar />
      <main className="mx-auto w-full max-w-3xl px-4 py-8 md:px-6">
        <Suspense fallback={<p className="text-sm text-slate-600">Yeniden planlama bilgileri yukleniyor...</p>}>
          <RebookContent />
        </Suspense>
      </main>
    </>
  );
}

function RebookContent() {
  const searchParams = useSearchParams();
  const token = searchParams.get("token") ?? "";
  const [validation, setValidation] = useState<RebookValidateResponse | null>(null);
  const [vet, setVet] = useState<VetDetailResponse | null>(null);
  const [slots, setSlots] = useState<SlotResponse[]>([]);
  const [selectedSlotId, setSelectedSlotId] = useState<string | null>(null);
  const [resultMessage, setResultMessage] = useState("");
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);

  useEffect(() => {
    let active = true;

    async function load() {
      if (!token) {
        setError("Yeniden planlama token'i bulunamadi.");
        setIsLoading(false);
        return;
      }

      try {
        const clinicSlug = getClinicSlug();
        const validationResponse = await validateRebookToken(clinicSlug, token);
        const preferredVetId = validationResponse.preferred_vet_id;

        if (!preferredVetId) {
          throw new Error("Token icin uygun veteriner bilgisi bulunamadi.");
        }

        const [vetResponse, slotResponse] = await Promise.all([
          getVetDetail(clinicSlug, preferredVetId),
          getAvailableSlots(clinicSlug, preferredVetId, addDaysIsoDate(0), addDaysIsoDate(14)),
        ]);

        if (!active) {
          return;
        }

        setValidation(validationResponse);
        setVet(vetResponse);
        setSlots(slotResponse.slots);
      } catch (err) {
        if (active) {
          setError(err instanceof Error ? err.message : "Yeniden planlama bilgileri yuklenemedi.");
        }
      } finally {
        if (active) {
          setIsLoading(false);
        }
      }
    }

    void load();

    return () => {
      active = false;
    };
  }, [token]);

  const timeSlots = useMemo(() => slots.map(toTimeSlot), [slots]);

  async function handleRebook() {
    if (!token || !validation?.preferred_vet_id || !selectedSlotId) {
      return;
    }

    setIsSubmitting(true);
    setError("");

    try {
      const result = await rebook(getClinicSlug(), {
        token,
        vet_id: validation.preferred_vet_id,
        slot_id: selectedSlotId,
      });
      setResultMessage(`Yeni randevu olusturuldu: ${result.vet_name} - ${formatDateTime(result.start_time)}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Randevu yeniden planlanamadi.");
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <>
      <h1 className="text-2xl font-bold text-slate-900">Randevu Yeniden Planlama</h1>
      <p className="mt-1 text-sm text-slate-600">SMS linkinden gelen token ile yeni saat secin.</p>

      {isLoading ? <p className="mt-5 text-sm text-slate-600">Yukleniyor...</p> : null}
      {error ? <p className="mt-5 rounded-xl bg-rose-50 p-4 text-sm text-rose-700">{error}</p> : null}

      {validation && vet ? (
        <section className="mt-5 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <p className="text-sm text-slate-700">Secilen veteriner: {vet.full_name}</p>
          {validation.original_start_time ? (
            <p className="mt-1 text-sm text-slate-500">Eski randevu: {formatDateTime(validation.original_start_time)}</p>
          ) : null}

          <p className="mb-2 mt-4 text-sm font-semibold text-slate-700">Yeni Saat</p>
          <SlotPicker slots={timeSlots} selectedSlotId={selectedSlotId} onSelectSlot={setSelectedSlotId} />

          <button
            type="button"
            disabled={!selectedSlotId || isSubmitting}
            onClick={() => void handleRebook()}
            className="mt-5 w-full rounded-xl bg-emerald-600 px-4 py-3 text-sm font-semibold text-white transition hover:bg-emerald-700 disabled:cursor-not-allowed disabled:bg-slate-300"
          >
            {isSubmitting ? "Guncelleniyor..." : "Yeni Saati Onayla"}
          </button>

          {resultMessage ? <p className="mt-3 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-800">{resultMessage}</p> : null}
        </section>
      ) : null}
    </>
  );
}
