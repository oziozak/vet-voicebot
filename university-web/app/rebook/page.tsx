"use client";

import Image from "next/image";
import Link from "next/link";
import { Suspense, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import { ApiError, getAvailableSlots, getClinicSlug, getVetDetail, getVets, rebook, validateRebookToken } from "@/lib/api";
import { Navbar } from "@/components/Navbar";
import { SlotPicker } from "@/components/SlotPicker";
import { addDaysIsoDate, formatDateTime, toTimeSlot } from "@/lib/format";
import type { RebookValidateResponse, SlotResponse, VetDetailResponse, VetResponse } from "@/lib/types";

type TokenState = "loading" | "valid" | "invalid";

function mapTokenError(error: unknown): string {
  if (error instanceof ApiError) {
    const detail = error.message.toLowerCase();
    if (detail.includes("expired")) {
      return "Yeniden planlama bağlantısının süresi dolmuş. Yeni bir randevu oluşturabilirsiniz.";
    }
    if (detail.includes("used")) {
      return "Bu bağlantı daha önce kullanılmış. Yeni randevu için normal akışla devam edin.";
    }
    if (detail.includes("invalid")) {
      return "Bağlantı doğrulanamadı. Lütfen size gelen en güncel SMS bağlantısını kullanın.";
    }
  }
  return "Yeniden planlama bağlantısı şu anda geçersiz veya kullanılamıyor.";
}

export default function RebookPage() {
  return (
    <>
      <Navbar />
      <main className="mx-auto w-full max-w-3xl px-4 py-6 sm:py-8 md:px-6">
        <Suspense fallback={<p className="text-sm text-slate-600">Yeniden planlama bilgileri yükleniyor...</p>}>
          <RebookContent />
        </Suspense>
      </main>
    </>
  );
}

function RebookContent() {
  const searchParams = useSearchParams();
  const token = searchParams.get("token") ?? "";
  const clinicSlug = getClinicSlug();

  const [tokenState, setTokenState] = useState<TokenState>("loading");
  const [tokenError, setTokenError] = useState("");
  const [validation, setValidation] = useState<RebookValidateResponse | null>(null);

  const [vets, setVets] = useState<VetResponse[]>([]);
  const [selectedVetId, setSelectedVetId] = useState("");
  const [selectedVetDetail, setSelectedVetDetail] = useState<VetDetailResponse | null>(null);
  const [slots, setSlots] = useState<SlotResponse[]>([]);
  const [selectedSlotId, setSelectedSlotId] = useState<string | null>(null);

  const [slotError, setSlotError] = useState("");
  const [isSlotsLoading, setIsSlotsLoading] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState("");
  const [successMessage, setSuccessMessage] = useState("");

  useEffect(() => {
    let active = true;

    async function loadInitial() {
      if (!token) {
        setTokenState("invalid");
        setTokenError("Yeniden planlama bağlantısında token bulunamadı.");
        return;
      }

      setTokenState("loading");
      setTokenError("");

      try {
        const [validateResponse, vetsResponse] = await Promise.all([
          validateRebookToken(clinicSlug, token),
          getVets(clinicSlug),
        ]);

        if (!active) {
          return;
        }

        setValidation(validateResponse);
        setVets(vetsResponse.vets);

        const preferredVetId = validateResponse.preferred_vet_id ?? vetsResponse.vets[0]?.id ?? "";
        if (!preferredVetId) {
          setTokenState("invalid");
          setTokenError("Bu bağlantı için uygun veteriner bulunamadı.");
          return;
        }

        setSelectedVetId(preferredVetId);
        setTokenState("valid");
      } catch (error) {
        if (!active) {
          return;
        }
        setTokenState("invalid");
        setTokenError(mapTokenError(error));
      }
    }

    void loadInitial();

    return () => {
      active = false;
    };
  }, [clinicSlug, token]);

  useEffect(() => {
    let active = true;

    async function loadVetAndSlots() {
      if (tokenState !== "valid" || !selectedVetId) {
        return;
      }

      setIsSlotsLoading(true);
      setSlotError("");
      setSelectedSlotId(null);

      try {
        const [vetDetailResponse, slotResponse] = await Promise.all([
          getVetDetail(clinicSlug, selectedVetId),
          getAvailableSlots(clinicSlug, selectedVetId, addDaysIsoDate(0), addDaysIsoDate(21)),
        ]);

        if (!active) {
          return;
        }

        setSelectedVetDetail(vetDetailResponse);
        setSlots(slotResponse.slots);
      } catch {
        if (!active) {
          return;
        }
        setSelectedVetDetail(null);
        setSlots([]);
        setSlotError("Seçilen veterinerin uygun saatleri yüklenemedi.");
      } finally {
        if (active) {
          setIsSlotsLoading(false);
        }
      }
    }

    void loadVetAndSlots();

    return () => {
      active = false;
    };
  }, [clinicSlug, selectedVetId, tokenState]);

  const timeSlots = useMemo(() => slots.map(toTimeSlot), [slots]);

  async function handleConfirm() {
    if (!token || !selectedVetId || !selectedSlotId) {
      return;
    }

    setIsSubmitting(true);
    setSubmitError("");

    try {
      const result = await rebook(clinicSlug, {
        token,
        vet_id: selectedVetId,
        slot_id: selectedSlotId,
      });
      setSuccessMessage(`Randevunuz başarıyla güncellendi: ${result.vet_name} - ${formatDateTime(result.start_time)}`);
    } catch (error) {
      setSubmitError(mapTokenError(error));
    } finally {
      setIsSubmitting(false);
    }
  }

  if (tokenState === "loading") {
    return <p className="text-sm text-slate-600">Yeniden planlama bilgileri yükleniyor...</p>;
  }

  if (tokenState === "invalid") {
    return (
      <section className="rounded-2xl border border-amber-200 bg-amber-50 p-5 shadow-sm">
        <h1 className="text-xl font-semibold text-amber-900">Bağlantı Kullanılamıyor</h1>
        <p className="mt-2 text-sm text-amber-800">{tokenError}</p>
        <div className="mt-4 flex flex-col gap-2 sm:flex-row">
          <Link href="/vets" className="rounded-lg bg-emerald-600 px-4 py-2 text-center text-sm font-semibold text-white">
            Yeni Randevu Oluştur
          </Link>
          <Link href="/" className="rounded-lg border border-amber-300 px-4 py-2 text-center text-sm font-semibold text-amber-900">
            Ana Sayfaya Dön
          </Link>
        </div>
      </section>
    );
  }

  if (successMessage) {
    return (
      <section className="rounded-2xl border border-emerald-200 bg-emerald-50 p-5 shadow-sm">
        <h1 className="text-xl font-semibold text-emerald-900">Randevu Güncellendi</h1>
        <p className="mt-2 text-sm text-emerald-800">{successMessage}</p>
        <div className="mt-4 flex flex-col gap-2 sm:flex-row">
          <Link href="/appointments" className="rounded-lg bg-emerald-600 px-4 py-2 text-center text-sm font-semibold text-white">
            Randevularıma Git
          </Link>
          <Link href="/vets" className="rounded-lg border border-emerald-300 px-4 py-2 text-center text-sm font-semibold text-emerald-800">
            Veterinerleri Gör
          </Link>
        </div>
      </section>
    );
  }

  return (
    <>
      <h1 className="text-2xl font-bold text-slate-900">Randevu Yeniden Planlama</h1>
      <p className="mt-1 text-sm text-slate-600">SMS bağlantınızla yeni veteriner ve saat seçimi yapabilirsiniz.</p>

      {validation ? (
        <section className="mt-4 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <p className="text-sm text-slate-700">Orijinal randevu no: #{validation.appointment_id}</p>
          {validation.original_start_time ? (
            <p className="mt-1 text-sm text-slate-600">Eski saat: {formatDateTime(validation.original_start_time)}</p>
          ) : null}
          {validation.preferred_vet_name ? (
            <p className="mt-1 text-sm text-slate-600">Önerilen veteriner: {validation.preferred_vet_name}</p>
          ) : null}
        </section>
      ) : null}

      <section className="mt-5 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm sm:p-5">
        <label htmlFor="vet-select" className="mb-1 block text-sm font-semibold text-slate-700">
          Veteriner Seçimi
        </label>
        <select
          id="vet-select"
          value={selectedVetId}
          onChange={(event) => setSelectedVetId(event.target.value)}
          className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
        >
          {vets.map((vet) => (
            <option key={vet.id} value={vet.id}>
              {vet.full_name}
              {validation?.preferred_vet_id === vet.id ? " (önerilen)" : ""}
            </option>
          ))}
        </select>

        {selectedVetDetail ? (
          <div className="mt-4 flex items-start gap-3 rounded-xl bg-slate-50 p-3">
            {selectedVetDetail.photo_url ? (
              <Image src={selectedVetDetail.photo_url} alt={selectedVetDetail.full_name} width={48} height={48} className="h-12 w-12 rounded-full object-cover" />
            ) : (
              <div className="flex h-12 w-12 items-center justify-center rounded-full bg-emerald-100 text-sm font-semibold text-emerald-700">
                {selectedVetDetail.full_name.slice(0, 1)}
              </div>
            )}
            <div>
              <p className="text-sm font-semibold text-slate-900">{selectedVetDetail.full_name}</p>
              <p className="text-xs text-slate-600">{selectedVetDetail.title || "Veteriner"}</p>
              <p className="text-xs text-slate-500">{selectedVetDetail.specialty || "Uzmanlık bilgisi belirtilmedi."}</p>
            </div>
          </div>
        ) : null}

        <p className="mb-2 mt-4 text-sm font-semibold text-slate-700">Yeni Saat Seçimi</p>
        {isSlotsLoading ? <p className="text-sm text-slate-600">Uygun saatler yükleniyor...</p> : null}
        {slotError ? <p className="rounded-xl bg-rose-50 p-3 text-sm text-rose-700">{slotError}</p> : null}
        {!isSlotsLoading && !slotError ? (
          <>
            <SlotPicker slots={timeSlots} selectedSlotId={selectedSlotId} onSelectSlot={setSelectedSlotId} />
            {slots.length === 0 ? <p className="mt-3 text-sm text-slate-600">Bu veteriner için açık saat bulunmuyor. Başka bir veteriner seçin.</p> : null}
          </>
        ) : null}

        {submitError ? <p className="mt-4 rounded-xl bg-rose-50 p-3 text-sm text-rose-700">{submitError}</p> : null}

        <button
          type="button"
          disabled={!selectedSlotId || isSubmitting}
          onClick={() => void handleConfirm()}
          className="mt-5 w-full rounded-xl bg-emerald-600 px-4 py-3 text-sm font-semibold text-white transition hover:bg-emerald-700 disabled:cursor-not-allowed disabled:bg-slate-300"
        >
          {isSubmitting ? "Güncelleniyor..." : "Yeniden Planlamayı Onayla"}
        </button>
      </section>
    </>
  );
}
