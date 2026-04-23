"use client";

import { useEffect, useState } from "react";
import { Navbar } from "@/components/Navbar";
import { VetDashboardTabs } from "@/components/VetDashboardTabs";
import { createMyVetSlot, deleteMyVetSlot, getClinicSlug, getMyVetSlots } from "@/lib/api";
import { getSessionUser } from "@/lib/auth";
import { addDaysIsoDate, formatDateTime, getStatusLabel } from "@/lib/format";
import type { SlotResponse, UserRead } from "@/lib/types";

function isVetRole(user: UserRead | null): boolean {
  return Boolean(user && ["vet", "personel", "admin", "superadmin"].includes(user.role));
}

export default function VetDashboardSlotsPage() {
  const [user, setUser] = useState<UserRead | null>(null);
  const [slots, setSlots] = useState<SlotResponse[]>([]);
  const [startAt, setStartAt] = useState("");
  const [endAt, setEndAt] = useState("");
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(true);

  async function loadSlots() {
    try {
      const items = await getMyVetSlots(getClinicSlug(), addDaysIsoDate(0), addDaysIsoDate(30));
      setSlots(items.slots);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Slotlar yüklenemedi.");
    } finally {
      setIsLoading(false);
    }
  }

  useEffect(() => {
    let active = true;

    void getSessionUser().then((sessionUser) => {
      if (!active) {
        return;
      }
      setUser(sessionUser);
      if (isVetRole(sessionUser)) {
        void loadSlots();
      } else {
        setIsLoading(false);
      }
    });

    return () => {
      active = false;
    };
  }, []);

  async function handleCreateSlot(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");

    try {
      await createMyVetSlot(getClinicSlug(), {
        start_at: new Date(startAt).toISOString(),
        end_at: new Date(endAt).toISOString(),
      });
      setStartAt("");
      setEndAt("");
      await loadSlots();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Slot oluşturulamadı.");
    }
  }

  async function handleDelete(slotId: string) {
    setError("");

    try {
      await deleteMyVetSlot(getClinicSlug(), slotId);
      await loadSlots();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Slot silinemedi.");
    }
  }

  return (
    <>
      <Navbar />
      <main className="mx-auto w-full max-w-5xl px-4 py-6 sm:py-8 md:px-6">
        <h1 className="text-2xl font-bold text-slate-900">Slot Yönetimi</h1>
        <p className="mt-2 text-sm text-slate-600">Yeni müsaitlik ekleyin ve sadece uygun durumdaki slotları silin.</p>
        <VetDashboardTabs />

        {!isLoading && !isVetRole(user) ? (
          <p className="mt-5 rounded-xl bg-amber-50 p-4 text-sm text-amber-800">Bu sayfa sadece veteriner/personel rollerine açıktır.</p>
        ) : null}
        {error ? <p className="mt-5 rounded-xl bg-rose-50 p-4 text-sm text-rose-700">{error}</p> : null}

        {isVetRole(user) ? (
          <>
            <form onSubmit={handleCreateSlot} className="mt-6 grid gap-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm md:grid-cols-[1fr_1fr_auto]">
              <input
                type="datetime-local"
                value={startAt}
                onChange={(event) => setStartAt(event.target.value)}
                className="rounded-lg border border-slate-200 px-3 py-2 text-sm"
                required
              />
              <input
                type="datetime-local"
                value={endAt}
                onChange={(event) => setEndAt(event.target.value)}
                className="rounded-lg border border-slate-200 px-3 py-2 text-sm"
                required
              />
              <button type="submit" className="rounded-xl bg-emerald-600 px-4 py-3 text-sm font-semibold text-white">
                Slot Ekle
              </button>
            </form>

            <section className="mt-6 space-y-3">
              {slots.map((slot) => (
                <article key={slot.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
                  <div>
                    <p className="text-sm font-semibold text-slate-900">{formatDateTime(slot.start_at)}</p>
                    <p className="text-xs text-slate-500">{getStatusLabel(slot.status)}</p>
                  </div>
                  <button
                    type="button"
                    onClick={() => void handleDelete(slot.id)}
                    disabled={slot.status !== "available"}
                    className="rounded-lg border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-700 disabled:cursor-not-allowed disabled:text-slate-400"
                  >
                    Sil
                  </button>
                </article>
              ))}
              {!isLoading && slots.length === 0 ? <p className="text-sm text-slate-600">Henüz slot bulunmuyor.</p> : null}
            </section>
          </>
        ) : null}
      </main>
    </>
  );
}
