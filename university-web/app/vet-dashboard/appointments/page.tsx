"use client";

import { useEffect, useState } from "react";
import { Navbar } from "@/components/Navbar";
import { VetDashboardTabs } from "@/components/VetDashboardTabs";
import { cancelVetAppointment, getClinicSlug, getMyVetAppointments } from "@/lib/api";
import { getSessionUser } from "@/lib/auth";
import { formatDateTime, getStatusLabel } from "@/lib/format";
import type { AppointmentMeItem, UserRead } from "@/lib/types";

function isVetRole(user: UserRead | null): boolean {
  return Boolean(user && ["vet", "personel", "admin", "superadmin"].includes(user.role));
}

export default function VetDashboardAppointmentsPage() {
  const [user, setUser] = useState<UserRead | null>(null);
  const [appointments, setAppointments] = useState<AppointmentMeItem[]>([]);
  const [error, setError] = useState("");
  const [isLoading, setIsLoading] = useState(true);

  async function loadAppointments() {
    try {
      const items = await getMyVetAppointments(getClinicSlug());
      setAppointments(items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Vet randevulari yuklenemedi.");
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
        void loadAppointments();
      } else {
        setIsLoading(false);
      }
    });

    return () => {
      active = false;
    };
  }, []);

  async function handleCancel(appointmentId: number) {
    if (!window.confirm("Bu randevuyu iptal etmek istediginize emin misiniz? Hastaya yeniden rezervasyon linki gonderilecektir.")) return;

    setError("");

    try {
      await cancelVetAppointment(getClinicSlug(), appointmentId);
      await loadAppointments();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Randevu iptal edilemedi.");
    }
  }

  return (
    <>
      <Navbar />
      <main className="mx-auto w-full max-w-5xl px-4 py-6 sm:py-8 md:px-6">
        <h1 className="text-2xl font-bold text-slate-900">Veteriner Randevulari</h1>
        <p className="mt-2 text-sm text-slate-600">Kendi uzerinizdeki randevulari goruntuleyin ve gerekirse iptal edin.</p>
        <VetDashboardTabs />

        {!isLoading && !isVetRole(user) ? (
          <p className="mt-5 rounded-xl bg-amber-50 p-4 text-sm text-amber-800">Bu sayfa sadece vet/personel rollerine aciktir.</p>
        ) : null}
        {error ? <p className="mt-5 rounded-xl bg-rose-50 p-4 text-sm text-rose-700">{error}</p> : null}

        {isVetRole(user) ? (
          <section className="mt-6 space-y-3">
            {appointments.map((item) => (
              <article key={item.appointment_id} className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm md:p-5">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <p className="text-sm font-semibold text-slate-900">{formatDateTime(item.start_time)}</p>
                    <p className="text-xs text-slate-500">{item.service_name || "Hizmet belirtilmedi"}</p>
                  </div>
                  <span className="rounded-full bg-slate-100 px-3 py-1 text-xs font-semibold text-slate-700">{getStatusLabel(item.status)}</span>
                </div>
                {item.status === "scheduled" ? (
                  <button
                    type="button"
                    onClick={() => void handleCancel(item.appointment_id)}
                    className="mt-3 rounded-lg border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-700 hover:border-rose-200 hover:text-rose-700"
                  >
                    Randevuyu Iptal Et
                  </button>
                ) : null}
              </article>
            ))}
            {!isLoading && appointments.length === 0 ? <p className="text-sm text-slate-600">Gosterilecek randevu bulunmuyor.</p> : null}
          </section>
        ) : null}
      </main>
    </>
  );
}
