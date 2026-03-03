"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useMemo, useState } from "react";
import { Navbar } from "@/components/Navbar";
import { SlotPicker } from "@/components/SlotPicker";
import { slotsByVetId, vets } from "@/lib/mock-data";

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
  const vetId = searchParams.get("vetId") ?? "1";
  const appointmentId = searchParams.get("appointmentId") ?? "APT-DEMO";

  const vet = vets.find((item) => item.id === vetId) ?? vets[0];
  const slots = slotsByVetId[vet.id] ?? [];

  const [selectedSlotId, setSelectedSlotId] = useState<string | null>(null);
  const [date, setDate] = useState("2026-03-05");
  const [confirmed, setConfirmed] = useState(false);

  const selectedSlot = useMemo(() => slots.find((slot) => slot.id === selectedSlotId), [selectedSlotId, slots]);

  return (
    <>
      <h1 className="text-2xl font-bold text-slate-900">Randevu Yeniden Planlama</h1>
      <p className="mt-1 text-sm text-slate-600">
        SMS linkinden geldiniz. Referans no: <span className="font-semibold">{appointmentId}</span>
      </p>

      <section className="mt-5 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
        <p className="text-sm text-slate-700">Secilen veteriner: {vet.name}</p>
        <label htmlFor="date" className="mb-1 mt-3 block text-sm font-semibold text-slate-700">
          Yeni Tarih
        </label>
        <input
          id="date"
          type="date"
          value={date}
          onChange={(event) => setDate(event.target.value)}
          className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
        />

        <p className="mb-2 mt-4 text-sm font-semibold text-slate-700">Yeni Saat</p>
        <SlotPicker slots={slots} selectedSlotId={selectedSlotId} onSelectSlot={setSelectedSlotId} />

        <button
          type="button"
          disabled={!selectedSlot}
          onClick={() => setConfirmed(true)}
          className="mt-5 w-full rounded-xl bg-emerald-600 px-4 py-3 text-sm font-semibold text-white transition hover:bg-emerald-700 disabled:cursor-not-allowed disabled:bg-slate-300"
        >
          Yeni Saati Onayla
        </button>

        {confirmed && selectedSlot ? (
          <p className="mt-3 rounded-lg bg-emerald-50 p-3 text-sm text-emerald-800">
            Randevunuz {date} tarihinde saat {selectedSlot.start} icin guncellendi. (Mock onay ekrani)
          </p>
        ) : null}

        <p className="mt-4 text-xs text-slate-500">
          Test linki:{" "}
          <Link href="/rebook?appointmentId=APT-1001&vetId=1" className="underline">
            /rebook?appointmentId=APT-1001&vetId=1
          </Link>
        </p>
      </section>
    </>
  );
}
