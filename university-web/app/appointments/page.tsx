import { Navbar } from "@/components/Navbar";
import { appointments } from "@/lib/mock-data";

const statusLabel: Record<string, string> = {
  onaylandi: "Onaylandi",
  beklemede: "Beklemede",
  tamamlandi: "Tamamlandi",
  iptal: "Iptal",
};

const statusClass: Record<string, string> = {
  onaylandi: "bg-emerald-100 text-emerald-700",
  beklemede: "bg-amber-100 text-amber-700",
  tamamlandi: "bg-sky-100 text-sky-700",
  iptal: "bg-rose-100 text-rose-700",
};

export default function AppointmentsPage() {
  return (
    <>
      <Navbar />
      <main className="mx-auto w-full max-w-5xl px-4 py-8 md:px-6">
        <h1 className="text-2xl font-bold text-slate-900">Randevularim</h1>
        <p className="mt-2 text-sm text-slate-600">Gecmis ve yaklasan tum randevularinizi bu ekranda yonetin.</p>

        <section className="mt-5 space-y-3">
          {appointments.map((item) => (
            <article key={item.id} className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm md:p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-sm font-semibold text-slate-900 md:text-base">{item.vetName}</h2>
                <span className={`rounded-full px-3 py-1 text-xs font-semibold ${statusClass[item.status]}`}>
                  {statusLabel[item.status]}
                </span>
              </div>
              <p className="mt-1 text-sm text-slate-600">{item.clinic}</p>
              <p className="mt-2 text-sm text-slate-700">
                {item.date} - {item.time} | {item.service}
              </p>
              <div className="mt-3 flex flex-wrap gap-2">
                <button className="rounded-lg border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-700 hover:border-emerald-200 hover:text-emerald-700">
                  Yeniden Planla
                </button>
                <button className="rounded-lg border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-700 hover:border-rose-200 hover:text-rose-700">
                  Iptal Et
                </button>
              </div>
            </article>
          ))}
        </section>
      </main>
    </>
  );
}
