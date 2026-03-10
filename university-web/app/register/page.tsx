"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Navbar } from "@/components/Navbar";
import { getSessionUser, loginJwt, registerUser } from "@/lib/auth";

export default function RegisterPage() {
  const router = useRouter();
  const [fullName, setFullName] = useState("");
  const [phoneNumber, setPhoneNumber] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [kvkkAccepted, setKvkkAccepted] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [isLoading, setIsLoading] = useState(false);

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setSuccess("");
    setIsLoading(true);

    if (!kvkkAccepted) {
      setError("Kayda devam etmek icin KVKK aydinlatma metnini okudugunuzu onaylamaniz gerekir.");
      setIsLoading(false);
      return;
    }

    try {
      await registerUser({
        email,
        password,
        full_name: fullName,
        phone_number: phoneNumber,
        role: "customer",
      });
      await loginJwt(email, password);
      setSuccess("Kayit tamamlandi. Yonlendiriliyorsunuz...");
      const user = await getSessionUser();
      if (user && ["vet", "personel", "admin", "superadmin"].includes(user.role)) {
        router.push("/vet-dashboard");
      } else {
        router.push("/appointments");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Kayit sirasinda hata olustu.");
    } finally {
      setIsLoading(false);
    }
  }

  return (
    <>
      <Navbar />
      <main className="mx-auto flex min-h-[70vh] w-full max-w-md items-center px-4 py-8">
        <section className="w-full rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <h1 className="text-2xl font-bold text-slate-900">Kayit Ol</h1>
          <p className="mt-1 text-sm text-slate-600">Yeni hasta hesabi olusturun</p>

          <form onSubmit={handleSubmit} className="mt-5 space-y-4">
            <div>
              <label htmlFor="fullName" className="mb-1 block text-sm font-semibold text-slate-700">
                Ad Soyad
              </label>
              <input
                id="fullName"
                value={fullName}
                onChange={(event) => setFullName(event.target.value)}
                className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
                placeholder="Orn. Elif Yilmaz"
              />
            </div>
            <div>
              <label htmlFor="phone" className="mb-1 block text-sm font-semibold text-slate-700">
                Telefon
              </label>
              <input
                id="phone"
                value={phoneNumber}
                onChange={(event) => setPhoneNumber(event.target.value)}
                className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
                placeholder="05xx xxx xx xx"
              />
            </div>
            <div>
              <label htmlFor="email" className="mb-1 block text-sm font-semibold text-slate-700">
                E-posta
              </label>
              <input
                id="email"
                type="email"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
                required
              />
            </div>
            <div>
              <label htmlFor="password" className="mb-1 block text-sm font-semibold text-slate-700">
                Sifre
              </label>
              <input
                id="password"
                type="password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
                required
              />
            </div>
            <section className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs leading-5 text-slate-700">
              <h2 className="text-sm font-semibold text-slate-900">KVKK Aydinlatma Metni</h2>
              <p className="mt-2">
                6698 sayili Kisisel Verilerin Korunmasi Kanunu kapsaminda paylastiginiz kimlik, iletisim ve saglik
                hizmeti surecine iliskin verileriniz; randevu olusturma, hizmet sunma, iletisim ve yasal
                yukumluluklerin yerine getirilmesi amaclariyla islenmektedir. Kisisel verileriniz ilgili mevzuat
                kapsaminda muhafaza edilir ve yetkili kurum/kuruluslar disinda ucuncu kisilerle paylasilmaz.
                KVKK kapsamindaki haklarinizi kullanmak icin bizimle iletisime gecebilirsiniz.
              </p>
            </section>

            <label className="flex items-start gap-2 text-xs text-slate-700">
              <input
                id="kvkkConsent"
                type="checkbox"
                checked={kvkkAccepted}
                onChange={(event) => setKvkkAccepted(event.target.checked)}
                className="mt-0.5 h-4 w-4 rounded border-slate-300 text-emerald-600 focus:ring-emerald-500"
                required
              />
              <span>KVKK aydinlatma metnini okudum ve kisisel verilerimin belirtilen kapsamda islenmesini kabul ediyorum.</span>
            </label>

            {error ? <p className="text-sm text-rose-600">{error}</p> : null}
            {success ? <p className="text-sm text-emerald-600">{success}</p> : null}

            <button
              type="submit"
              disabled={isLoading}
              className="w-full rounded-xl bg-emerald-600 px-4 py-3 text-sm font-semibold text-white transition hover:bg-emerald-700 disabled:cursor-not-allowed disabled:bg-slate-300"
            >
              {isLoading ? "Kayit Yapiliyor..." : "Kayit Ol"}
            </button>
          </form>

          <p className="mt-4 text-sm text-slate-600">
            Zaten hesabin var mi?{" "}
            <Link href="/login" className="font-semibold text-emerald-700 hover:text-emerald-800">
              Giris yap
            </Link>
          </p>
        </section>
      </main>
    </>
  );
}
