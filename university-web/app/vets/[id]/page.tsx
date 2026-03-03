"use client";

import Link from "next/link";
import { use, useEffect, useState } from "react";
import { Navbar } from "@/components/Navbar";
import { getAvailableSlots, getClinicSlug, getVetDetail } from "@/lib/api";
import { addDaysIsoDate, formatDateTime } from "@/lib/format";
import type { SlotResponse, VetDetailResponse } from "@/lib/types";

export default function VetDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [vet, setVet] = useState<VetDetailResponse | null>(null);
  const [slots, setSlots] = useState<SlotResponse[]>([]);
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    let active = true;
    const clinicSlug = getClinicSlug();

    void Promise.all([
      getVetDetail(clinicSlug, id),
      getAvailableSlots(clinicSlug, id, addDaysIsoDate(0), addDaysIsoDate(14)),
    ])
      .then(([vetResponse, slotResponse]) => {
        if (!active) {
          return;
        }
        setVet(vetResponse);
        setSlots(slotResponse.slots);
      })
      .catch((err: unknown) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Veteriner bilgileri yuklenemedi.");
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
  }, [id]);

  return (
    <>
      <Navbar />
      <main className="mx-auto w-full max-w-4xl px-4 py-8 md:px-6">
        {isLoading ? <p className="text-sm text-slate-600">Veteriner bilgileri yukleniyor...</p> : null}
        {error ? <p className="rounded-xl bg-rose-50 p-4 text-sm text-rose-700">{error}</p> : null}

        {vet ? (
          <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <h1 className="text-2xl font-bold text-slate-900">{vet.full_name}</h1>
                <p className="text-sm text-slate-600">{vet.title || "Veteriner"}</p>
                <p className="mt-1 text-sm text-slate-500">{vet.specialty || "Uzmanlik bilgisi belirtilmedi."}</p>
              </div>
              <span className="rounded-full bg-emerald-100 px-3 py-1 text-xs font-semibold text-emerald-700">
                {slots.length} uygun slot
              </span>
            </div>

            <p className="mt-4 text-sm text-slate-700">{vet.bio || "Veteriner hakkinda ek aciklama bulunmuyor."}</p>

            <div className="mt-6 rounded-xl bg-slate-50 p-4">
              <h2 className="text-sm font-semibold text-slate-900">Yaklasan Musaitlikler</h2>
              <div className="mt-3 space-y-2">
                {slots.slice(0, 5).map((slot) => (
                  <p key={slot.id} className="text-sm text-slate-700">
                    {formatDateTime(slot.start_at)}
                  </p>
                ))}
                {slots.length === 0 ? <p className="text-sm text-slate-600">Bu veteriner icin acik slot bulunamadi.</p> : null}
              </div>
            </div>

            <div className="mt-6 flex flex-wrap gap-3">
              <Link
                href={`/book/${vet.id}`}
                className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-emerald-700"
              >
                Randevu Akisina Git
              </Link>
              <Link
                href="/vets"
                className="rounded-lg border border-slate-200 bg-white px-4 py-2 text-sm font-semibold text-slate-700 transition hover:border-emerald-200 hover:text-emerald-700"
              >
                Listeye Don
              </Link>
            </div>
          </section>
        ) : null}
      </main>
    </>
  );
}
