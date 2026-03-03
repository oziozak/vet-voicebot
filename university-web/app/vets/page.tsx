"use client";

import { useEffect, useState } from "react";
import { Navbar } from "@/components/Navbar";
import { VetCard } from "@/components/VetCard";
import { getClinicSlug, getVets } from "@/lib/api";
import type { VetResponse } from "@/lib/types";

export default function VetsPage() {
  const [vets, setVets] = useState<VetResponse[]>([]);
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    let active = true;

    void getVets(getClinicSlug())
      .then((response) => {
        if (active) {
          setVets(response.vets);
        }
      })
      .catch((err: unknown) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Veteriner listesi yuklenemedi.");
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
  }, []);

  return (
    <>
      <Navbar />
      <main className="mx-auto w-full max-w-6xl px-4 py-8 md:px-6">
        <h1 className="text-2xl font-bold text-slate-900 md:text-3xl">Veteriner Listesi</h1>
        <p className="mt-2 text-sm text-slate-600">Universite klinigindeki aktif ve halka acik veterinerler.</p>

        {isLoading ? <p className="mt-6 text-sm text-slate-600">Veterinerler yukleniyor...</p> : null}
        {error ? <p className="mt-6 rounded-xl bg-rose-50 p-4 text-sm text-rose-700">{error}</p> : null}

        {!isLoading && !error ? (
          <section className="mt-6 grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {vets.map((vet) => (
              <VetCard key={vet.id} vet={vet} />
            ))}
            {vets.length === 0 ? <p className="text-sm text-slate-600">Gosterilecek veteriner bulunamadi.</p> : null}
          </section>
        ) : null}
      </main>
    </>
  );
}
