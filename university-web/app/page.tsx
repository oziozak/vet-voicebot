import Link from "next/link";
import { Navbar } from "@/components/Navbar";

export default function LandingPage() {
  return (
    <>
      <Navbar />
      <main className="mx-auto w-full max-w-6xl px-4 pb-10 pt-8 md:px-6 md:pt-12">
        <section className="rounded-3xl border border-emerald-100 bg-white/85 p-6 shadow-sm md:p-10">
          <p className="inline-flex rounded-full bg-emerald-100 px-3 py-1 text-xs font-semibold text-emerald-700">
            Üniversite Veteriner Randevu MVP
          </p>
          <h1 className="mt-4 max-w-3xl text-3xl font-bold leading-tight text-slate-900 md:text-5xl">
            Evcil hayvanınız için uygun veterineri bulun, dakikalar içinde randevu oluşturun.
          </h1>
          <p className="mt-4 max-w-2xl text-sm text-slate-600 md:text-base">
            Bu arayüz artık FastAPI university endpoint&apos;lerine bağlıdır: gerçek veteriner listesi, müsait slotlar,
            JWT girişi ve yeniden planlama akışlarını aynı uygulamada sunar.
          </p>

          <div className="mt-6 flex flex-wrap gap-3">
            <Link
              href="/vets"
              className="rounded-xl bg-emerald-600 px-5 py-3 text-sm font-semibold text-white transition hover:bg-emerald-700"
            >
              Veterinerleri Gör
            </Link>
            <Link
              href="/login"
              className="rounded-xl border border-slate-200 bg-white px-5 py-3 text-sm font-semibold text-slate-700 transition hover:border-emerald-200 hover:text-emerald-700"
            >
              Hasta Girişi
            </Link>
          </div>
        </section>

        <section className="mt-6 grid gap-4 md:grid-cols-3">
          {[
            ["Hızlı Seçim", "Uzmanlık alanına göre filtrele ve uygun zamanı seç."],
            ["Güvenli Kayıt", "FastAPI JWT ile giriş/kayıt akışını kullan."],
            ["Tekrar Randevu", "SMS linkinden tek tıkla yeni saat seç."],
          ].map(([title, text]) => (
            <article key={title} className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
              <h2 className="text-base font-semibold text-slate-900">{title}</h2>
              <p className="mt-2 text-sm text-slate-600">{text}</p>
            </article>
          ))}
        </section>
      </main>
    </>
  );
}
