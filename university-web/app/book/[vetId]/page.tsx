"use client";

import Image from "next/image";
import { use, useEffect, useMemo, useState } from "react";
import { BookingConfirmation } from "@/components/BookingConfirmation";
import { Navbar } from "@/components/Navbar";
import { SlotPicker } from "@/components/SlotPicker";
import { createAppointment, getAvailableSlots, getClinicSlug, getVetDetail } from "@/lib/api";
import { getSessionUser } from "@/lib/auth";
import { addDaysIsoDate, formatDateTime, toTimeSlot } from "@/lib/format";
import type { BookingResponse, SlotResponse, UserRead, VetDetailResponse } from "@/lib/types";

export default function BookPage({ params }: { params: Promise<{ vetId: string }> }) {
  const { vetId } = use(params);
  const [vet, setVet] = useState<VetDetailResponse | null>(null);
  const [slots, setSlots] = useState<SlotResponse[]>([]);
  const [selectedSlotId, setSelectedSlotId] = useState<string | null>(null);
  const [ownerName, setOwnerName] = useState("");
  const [ownerPhone, setOwnerPhone] = useState("");
  const [ownerEmail, setOwnerEmail] = useState("");
  const [petName, setPetName] = useState("");
  const [petSpecies, setPetSpecies] = useState("");
  const [serviceName, setServiceName] = useState("");
  const [sessionUser, setSessionUser] = useState<UserRead | null>(null);
  const [result, setResult] = useState<BookingResponse | null>(null);
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [isSubmitting, setIsSubmitting] = useState(false);

  useEffect(() => {
    let active = true;
    const clinicSlug = getClinicSlug();

    void Promise.all([
      getVetDetail(clinicSlug, vetId),
      getAvailableSlots(clinicSlug, vetId, addDaysIsoDate(0), addDaysIsoDate(14)),
      getSessionUser(),
    ])
      .then(([vetResponse, slotResponse, user]) => {
        if (!active) {
          return;
        }
        setVet(vetResponse);
        setSlots(slotResponse.slots);
        setSessionUser(user);
        setOwnerName(user?.full_name ?? "");
        setOwnerPhone(user?.phone_number ?? "");
        setOwnerEmail(user?.email ?? "");
      })
      .catch((err: unknown) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Randevu akışı yüklenemedi.");
        }
      })
      .finally(() => {
        if (active) {
          setIsLoading(false);
        }
      });

    return () => {
      active = false;
    };
  }, [vetId]);

  const timeSlots = useMemo(() => slots.map(toTimeSlot), [slots]);
  const selectedSlot = useMemo(() => slots.find((slot) => slot.id === selectedSlotId), [selectedSlotId, slots]);

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedSlotId) {
      return;
    }

    setIsSubmitting(true);
    setError("");

    try {
      const booking = await createAppointment(getClinicSlug(), {
        vet_id: vetId,
        slot_id: selectedSlotId,
        owner_name: ownerName,
        owner_phone: ownerPhone,
        owner_email: ownerEmail || undefined,
        pet_name: petName || undefined,
        pet_species: petSpecies || undefined,
        service_name: serviceName || undefined,
      });
      setResult(booking);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Randevu oluşturulamadı.");
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <>
      <Navbar />
      <main className="mx-auto w-full max-w-3xl px-4 py-6 sm:py-8 md:px-6">
        <h1 className="text-2xl font-bold text-slate-900">Randevu Oluştur</h1>
        <p className="mt-1 text-sm text-slate-600">{vet?.full_name || "Veteriner"} için uygun tarih ve saat seçin.</p>
        {sessionUser ? <p className="mt-2 text-xs text-slate-500">Giriş yapan kullanıcı: {sessionUser.email}</p> : null}

        {isLoading ? <p className="mt-6 text-sm text-slate-600">Form yükleniyor...</p> : null}
        {error ? <p className="mt-6 rounded-xl bg-rose-50 p-4 text-sm text-rose-700">{error}</p> : null}

        {vet ? (
          <section className="mt-4 flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-3 shadow-sm">
            {vet.photo_url ? (
              <Image src={vet.photo_url} alt={vet.full_name} width={48} height={48} className="h-12 w-12 rounded-full object-cover" />
            ) : (
              <div className="flex h-12 w-12 items-center justify-center rounded-full bg-emerald-100 text-sm font-semibold text-emerald-700">
                {vet.full_name.slice(0, 1)}
              </div>
            )}
            <div>
              <p className="text-sm font-semibold text-slate-900">{vet.full_name}</p>
              <p className="text-xs text-slate-600">{vet.specialty || vet.title || "Veteriner"}</p>
            </div>
          </section>
        ) : null}

        {!isLoading && vet ? (
          <form onSubmit={handleSubmit} className="mt-6 space-y-5 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
            <div>
              <p className="mb-2 text-sm font-semibold text-slate-700">Müsait Saatler</p>
              <SlotPicker slots={timeSlots} selectedSlotId={selectedSlotId} onSelectSlot={setSelectedSlotId} />
            </div>

            <div className="grid gap-4 md:grid-cols-2">
              <div>
                <label htmlFor="ownerName" className="mb-1 block text-sm font-semibold text-slate-700">
                  Hasta Sahibi
                </label>
                <input
                  id="ownerName"
                  type="text"
                  value={ownerName}
                  onChange={(event) => setOwnerName(event.target.value)}
                  className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
                  required
                />
              </div>
              <div>
                <label htmlFor="ownerPhone" className="mb-1 block text-sm font-semibold text-slate-700">
                  Telefon
                </label>
                <input
                  id="ownerPhone"
                  type="tel"
                  value={ownerPhone}
                  onChange={(event) => setOwnerPhone(event.target.value)}
                  className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
                  required
                />
              </div>
              <div>
                <label htmlFor="ownerEmail" className="mb-1 block text-sm font-semibold text-slate-700">
                  E-posta
                </label>
                <input
                  id="ownerEmail"
                  type="email"
                  value={ownerEmail}
                  onChange={(event) => setOwnerEmail(event.target.value)}
                  className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label htmlFor="serviceName" className="mb-1 block text-sm font-semibold text-slate-700">
                  Hizmet
                </label>
                <input
                  id="serviceName"
                  type="text"
                  value={serviceName}
                  onChange={(event) => setServiceName(event.target.value)}
                  className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
                  placeholder="Genel muayene"
                />
              </div>
              <div>
                <label htmlFor="petName" className="mb-1 block text-sm font-semibold text-slate-700">
                  Hayvan Adı
                </label>
                <input
                  id="petName"
                  type="text"
                  value={petName}
                  onChange={(event) => setPetName(event.target.value)}
                  className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
                />
              </div>
              <div>
                <label htmlFor="petSpecies" className="mb-1 block text-sm font-semibold text-slate-700">
                  Tür
                </label>
                <input
                  id="petSpecies"
                  type="text"
                  value={petSpecies}
                  onChange={(event) => setPetSpecies(event.target.value)}
                  className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
                  placeholder="Kedi"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={!selectedSlotId || isSubmitting}
              className="w-full rounded-xl bg-emerald-600 px-4 py-3 text-sm font-semibold text-white transition hover:bg-emerald-700 disabled:cursor-not-allowed disabled:bg-slate-300"
            >
              {isSubmitting ? "Oluşturuluyor..." : "Randevu Talebi Oluştur"}
            </button>
          </form>
        ) : null}

        {result && selectedSlot ? (
          <div className="mt-4">
            <BookingConfirmation
              vetName={result.vet_name}
              dateTime={formatDateTime(selectedSlot.start_at)}
              ownerName={ownerName}
              petName={petName}
            />
          </div>
        ) : null}
      </main>
    </>
  );
}
