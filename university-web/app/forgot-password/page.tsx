"use client";

import Link from "next/link";
import { useState } from "react";
import { Navbar } from "@/components/Navbar";
import { requestPasswordReset } from "@/lib/auth";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);

  async function handleSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setSuccess("");
    setIsSubmitting(true);

    try {
      await requestPasswordReset(email);
      setSuccess(
        "Eğer bu e-posta adresi sistemde kayıtlıysa şifre sıfırlama bağlantısı kısa süre içinde gönderilecektir.",
      );
      setEmail("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Şifre sıfırlama isteği gönderilemedi.");
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <>
      <Navbar />
      <main className="mx-auto flex min-h-[70vh] w-full max-w-md items-center px-4 py-8">
        <section className="w-full rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          <h1 className="text-2xl font-bold text-slate-900">Şifremi Unuttum</h1>
          <p className="mt-1 text-sm text-slate-600">
            Hesabınıza ait e-posta adresini girin, size şifre sıfırlama bağlantısı gönderelim.
          </p>

          <form onSubmit={handleSubmit} className="mt-5 space-y-4">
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
                placeholder="ornek@posta.com"
                required
              />
            </div>

            {error ? <p className="text-sm text-rose-600">{error}</p> : null}
            {success ? <p className="text-sm text-emerald-600">{success}</p> : null}

            <button
              type="submit"
              disabled={isSubmitting}
              className="w-full rounded-xl bg-emerald-600 px-4 py-3 text-sm font-semibold text-white transition hover:bg-emerald-700 disabled:cursor-not-allowed disabled:bg-slate-300"
            >
              {isSubmitting ? "Gönderiliyor..." : "Sıfırlama Bağlantısı Gönder"}
            </button>
          </form>

          <div className="mt-4 flex flex-wrap gap-3 text-sm text-slate-600">
            <Link href="/login" className="font-semibold text-emerald-700 hover:text-emerald-800">
              Giriş sayfasına dön
            </Link>
            <Link href="/register" className="font-semibold text-emerald-700 hover:text-emerald-800">
              Yeni hesap oluştur
            </Link>
          </div>
        </section>
      </main>
    </>
  );
}
