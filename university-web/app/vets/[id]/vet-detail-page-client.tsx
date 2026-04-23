"use client";

import Image from "next/image";
import Link from "next/link";
import { use, useEffect, useState } from "react";
import { Navbar } from "@/components/Navbar";
import { getAvailableSlots, getClinicSlug, getVetDetail } from "@/lib/api";
import { addDaysIsoDate, formatDateTime } from "@/lib/format";
import type { SlotResponse, VetDetailResponse } from "@/lib/types";

export function VetDetailPageClient({ params }: { params: Promise<{ id: string }> }) {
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
      .catch(() => {
        if (active) {
          setError("Veteriner bilgileri yüklenemedi. Lütfen tekrar deneyin.");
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
      <main className="mx-auto w-full max-w-4xl px-4 py-6 sm:py-8 md:px-6">
        {isLoading ? <p className="text-sm text-slate-600">Veteriner bilgileri yükleniyor...</p> : null}
        {error ? <p className="rounded-xl bg-rose-50 p-4 text-sm text-rose-700">{error}</p> : null}

        {!isLoading && !error && !vet ? (
          <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
            <h1 className="text-xl font-semibold text-slate-900">Veteriner bulunamadı</h1>
            <p className="mt-2 text-sm text-slate-600">Aradığınız profile şu anda ulaşılamıyor.</p>
            <Link href="/vets" className="mt-4 inline-block rounded-lg bg-emerald-600 px-4 py-2 text-sm font-semibold text-white">
              Listeye Dön
            </Link>
          </section>
        ) : null}

        {vet ? (
          <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm sm:p-6">
            <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
              <div className="flex items-start gap-3">
                {vet.photo_url ? (
                  <Image src={vet.photo_url} alt={vet.full_name} width={64} height={64} className="h-16 w-16 rounded-full object-cover" />
                ) : (
                  <div className="flex h-16 w-16 items-center justify-center rounded-full bg-emerald-100 text-lg font-semibold text-emerald-700">
                    {vet.full_name.slice(0, 1)}
                  </div>
                )}
                <div>
                  <h1 className="text-2xl font-bold text-slate-900">{vet.full_name}</h1>
                  <p className="text-sm text-slate-600">{vet.title || "Veteriner"}</p>
                  <p className="mt-1 text-sm text-slate-500">{vet.specialty || "Uzmanlık bilgisi belirtilmedi."}</p>
                </div>
              </div>
              <span className="self-start rounded-full bg-emerald-100 px-3 py-1 text-xs font-semibold text-emerald-700">
                {slots.length} uygun slot
              </span>
            </div>

            <p className="mt-4 text-sm text-slate-700">{vet.bio || "Veteriner hakkında ek açıklama bulunmuyor."}</p>

            <div className="mt-6 rounded-xl bg-slate-50 p-4">
              <h2 className="text-sm font-semibold text-slate-900">Yaklaşan Müsaitlikler</h2>
              <div className="mt-3 space-y-2">
                {slots.slice(0, 5).map((slot) => (
                  <p key={slot.id} className="text-sm text-slate-700">
                    {formatDateTime(slot.start_at)}
                  </p>
                ))}
                {slots.length === 0 ? <p className="text-sm text-slate-600">Bu veteriner için açık slot bulunamadı.</p> : null}
              </div>
            </div>

            <div className="mt-6 flex flex-col gap-2 sm:flex-row sm:flex-wrap">
              <Link
                href={`/book/${vet.id}`}
                className="w-full rounded-lg bg-emerald-600 px-4 py-2 text-center text-sm font-semibold text-white transition hover:bg-emerald-700 sm:w-auto"
              >
                Randevu Akışına Git
              </Link>
              <Link
                href="/vets"
                className="w-full rounded-lg border border-slate-200 bg-white px-4 py-2 text-center text-sm font-semibold text-slate-700 transition hover:border-emerald-200 hover:text-emerald-700 sm:w-auto"
              >
                Listeye Dön
              </Link>
            </div>
          </section>
        ) : null}
      </main>
    </>
  );
}
