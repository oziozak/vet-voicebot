"use client";

import { use, useMemo, useState } from "react";
import { notFound } from "next/navigation";
import { BookingConfirmation } from "@/components/BookingConfirmation";
import { Navbar } from "@/components/Navbar";
import { SlotPicker } from "@/components/SlotPicker";
import { slotsByVetId, vets } from "@/lib/mock-data";

export default function BookPage({ params }: { params: Promise<{ vetId: string }> }) {
  const { vetId } = use(params);
  const vet = vets.find((item) => item.id === vetId);

  if (!vet) {
    notFound();
  }

  const slots = slotsByVetId[vet.id] ?? [];
  const [selectedSlotId, setSelectedSlotId] = useState<string | null>(null);
  const [ownerName, setOwnerName] = useState("");
  const [petName, setPetName] = useState("");
  const [date, setDate] = useState("2026-03-01");
  const [showSummary, setShowSummary] = useState(false);

  const selectedSlot = useMemo(() => slots.find((slot) => slot.id === selectedSlotId), [selectedSlotId, slots]);

  function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedSlot || !ownerName || !petName) return;
    setShowSummary(true);
  }

  return (
    <>
      <Navbar />
      <main className="mx-auto w-full max-w-3xl px-4 py-8 md:px-6">
        <h1 className="text-2xl font-bold text-slate-900">Randevu Olustur</h1>
        <p className="mt-1 text-sm text-slate-600">{vet.name} icin uygun tarih ve saat secin.</p>

        <form onSubmit={handleSubmit} className="mt-6 space-y-5 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <div>
            <label htmlFor="date" className="mb-1 block text-sm font-semibold text-slate-700">
              Tarih
            </label>
            <input
              id="date"
              type="date"
              value={date}
              onChange={(event) => setDate(event.target.value)}
              className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
            />
          </div>

          <div>
            <p className="mb-2 text-sm font-semibold text-slate-700">Musait Saatler</p>
            <SlotPicker slots={slots} selectedSlotId={selectedSlotId} onSelectSlot={setSelectedSlotId} />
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
                placeholder="Orn. Elif Yilmaz"
                className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
                required
              />
            </div>
            <div>
              <label htmlFor="petName" className="mb-1 block text-sm font-semibold text-slate-700">
                Hayvan Adi
              </label>
              <input
                id="petName"
                type="text"
                value={petName}
                onChange={(event) => setPetName(event.target.value)}
                placeholder="Orn. Mia"
                className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
                required
              />
            </div>
          </div>

          <button
            type="submit"
            disabled={!selectedSlotId}
            className="w-full rounded-xl bg-emerald-600 px-4 py-3 text-sm font-semibold text-white transition hover:bg-emerald-700 disabled:cursor-not-allowed disabled:bg-slate-300"
          >
            Randevu Talebi Olustur
          </button>
        </form>

        {showSummary && selectedSlot ? (
          <div className="mt-4">
            <BookingConfirmation
              vetName={vet.name}
              date={date}
              time={selectedSlot.start}
              ownerName={ownerName}
              petName={petName}
            />
          </div>
        ) : null}
      </main>
    </>
  );
}
